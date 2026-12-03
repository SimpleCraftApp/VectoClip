"""Isolate warm HIP preprocessing, transfers, forward, and synchronization."""
import argparse
from pathlib import Path
from statistics import median
from time import perf_counter

from fixture import draw_scene
from stage0 import atomic_json
from vectoclip.provider import ClipProvider, MODELS


def sample(model, images):
    start = perf_counter()
    pixels = model.processor(images=images, return_tensors="pt")["pixel_values"]
    pre = perf_counter()
    on_device = pixels.to(device=model.device, dtype=model.dtype)
    model.sync()
    uploaded = perf_counter()
    with model.torch.inference_mode():
        vectors = model.normalize(model.model.get_image_features(on_device))
        model.sync()
    encoded = perf_counter()
    vectors = vectors.cpu()
    model.sync()
    downloaded = perf_counter()
    if not model.torch.isfinite(vectors).all():
        raise RuntimeError("Invalid output")
    return {"preprocess_ms": (pre - start) * 1000, "upload_sync_ms": (uploaded - pre) * 1000,
            "forward_sync_ms": (encoded - uploaded) * 1000,
            "readback_sync_ms": (downloaded - encoded) * 1000}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--precision", choices=["fp32", "fp16"], default="fp16")
    parser.add_argument("--model", choices=MODELS, default="clip")
    parser.add_argument("--batch", type=int, action="append")
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--output", type=Path, default=Path("runs/hip-profile.json"))
    args = parser.parse_args()
    batches = args.batch or [2, 8, 16]
    if not 1 <= args.repeats <= 100 or any(not 1 <= batch <= 32 for batch in batches):
        parser.error("Invalid batch or repeat count")
    provider = ClipProvider("hip", args.precision, 6, args.model)
    model = provider.load()
    results = []
    for batch in batches:
        images = [draw_scene(index % 4, index) for index in range(batch)]
        sample(model, images)
        sample(model, images)
        rows = [sample(model, images) for _ in range(args.repeats)]
        results.append({"batch": batch, "repeats": args.repeats, "median": {
            label: median(row[label] for row in rows) for label in rows[0]
        }})
    atomic_json(args.output, {"precision": args.precision, "model": provider.signature,
                              "execution": provider.evidence(),
                              "results": results})


if __name__ == "__main__":
    main()
