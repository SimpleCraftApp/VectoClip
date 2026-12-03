"""Verify normalized similarity and native HIP precision parity."""
import argparse
import gc
from pathlib import Path

import numpy as np

from fixture import draw_scene
from stage0 import atomic_json
from vectoclip.provider import ClipProvider, MODELS

PROMPTS = [
    "a quiet emotional moment with a sad character",
    "a fast illustrated fight between two characters",
    "a sunset over a mountain landscape",
    "an empty room with a table",
]


def measure(model, precision):
    provider = ClipProvider("hip", precision, 6, model)
    clip = provider.load()
    images = [draw_scene(index % 4, index) for index in range(12)]
    image_vectors, _, _ = provider.images(images)
    text_vectors = provider.texts(PROMPTS)
    similarity = image_vectors @ text_vectors.T
    norms = np.r_[np.linalg.norm(image_vectors, axis=1), np.linalg.norm(text_vectors, axis=1)]
    norm_error = float(np.max(np.abs(norms - 1.)))
    if norm_error > .0001 or not np.isfinite(similarity).all():
        raise RuntimeError("The provider returned invalid normalized vectors")
    if clip.siglip:
        inputs = clip.processor(text=PROMPTS, images=images, return_tensors="pt",
                                 padding="max_length", truncation=True, max_length=64)
        tensors = {name: value.to(device=clip.device, dtype=clip.dtype) if value.is_floating_point()
                   else value.to(device=clip.device) for name, value in inputs.items()}
        with clip.torch.inference_mode():
            native = clip.model(**tensors).logits_per_image.float().cpu().numpy()
            scale = float(clip.model.logit_scale.float().exp().item())
            bias = float(clip.model.logit_bias.float().item())
        native_error = float(np.max(np.abs((native - bias) / scale - similarity)))
        if native_error > .004:
            raise RuntimeError("Cached cosine scores disagree with the published SigLIP logit transform")
    else:
        native_error = None
    evidence = provider.evidence()
    torch = clip.torch
    del provider, clip
    gc.collect()
    torch.cuda.empty_cache()
    return similarity, {"norm_max_error": norm_error, "native_cosine_max_error": native_error,
                        "execution": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fp32, reference = measure(args.model, "fp32")
    fp16, alternative = measure(args.model, "fp16")
    max_delta = float(np.max(np.abs(fp32 - fp16)))
    atomic_json(args.output, {"model": MODELS[args.model], "prompts": PROMPTS,
                              "fp32": reference, "fp16": alternative,
                              "max_cosine_delta": max_delta,
                              "top_prompt_matches": int(np.sum(fp32.argmax(1) == fp16.argmax(1))),
                              "frames": fp32.shape[0]})
    if max_delta > .004:
        raise SystemExit("FP16 differs from FP32 by more than the allowed cosine tolerance")


if __name__ == "__main__":
    main()
