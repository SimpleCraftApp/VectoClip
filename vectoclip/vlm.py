"""Pinned Qwen3-VL inference through native PyTorch."""
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from stage0 import snapshot
from .media import SECOND

MODELS = {"2b": "Qwen/Qwen3-VL-2B-Instruct", "4b": "Qwen/Qwen3-VL-4B-Instruct"}


def lock_path(model):
    path = Path(__file__).resolve().parent.parent / f"qwen3-vl-{model}-lock.json"
    if not path.is_file():
        raise ValueError(f"No verified checkpoint manifest is available for {model}")
    return path


def download(model):
    return snapshot(True, MODELS[model], lock_path(model))


def video_clock(frames):
    # Qwen's timestamp placeholders compute frame_index / fps. Use a
    # microsecond clock to represent the actual offsets of sampled VFR frames.
    indices = [round(frame["timestamp_s"] * SECOND) for frame in frames]
    return {"total_num_frames": indices[-1] + 1, "fps": float(SECOND),
            "frames_indices": indices, "duration": (indices[-1] + 1) / SECOND}


def video_pixels(images):
    width = max(img.width for img in images)
    height = max(img.height for img in images)
    padded = []
    for image in images:
        if image.size != (width, height):
            canvas = Image.new("RGB", (width, height))
            canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
            image = canvas
        padded.append(np.asarray(image))
    return np.stack(padded)


class Qwen:
    def __init__(self, model, backend, precision, input_mode, gpu_mib):
        if backend not in ("hip", "cpu") or precision not in ("fp16", "bf16", "fp32"):
            raise ValueError("Unsupported contextual backend or precision")
        if input_mode not in ("images", "video"):
            raise ValueError("Unsupported visual input mode")
        self.alias = model
        self.backend = backend
        self.precision = precision
        self.mode = input_mode
        self.gpu_mib = gpu_mib
        self.network = None
        self.load_s = 0.
        self.lock = lock_path(model)
        try:
            vision = version("torchvision")
        except PackageNotFoundError as error:
            raise RuntimeError("Contextual inference requires torchvision matched to the PyTorch wheel") from error
        self.identity = {
            "model": MODELS[model], "checkpoint": json.loads(self.lock.read_text(encoding="utf-8")),
            "backend": backend, "precision": precision, "input": input_mode,
            "torch": version("torch"), "torchvision": vision,
            "transformers": version("transformers"), "attention": "sdpa", "recipe": 1,
        }

    def load(self):
        if self.network is not None:
            return
        began = perf_counter()
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

        self.torch = torch
        self.device = "cuda" if self.backend == "hip" else "cpu"
        self.dtype = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": torch.float32}[self.precision]
        path, _ = snapshot(False, MODELS[self.alias], self.lock)
        if self.backend == "hip":
            if not torch.version.hip or not torch.cuda.is_available():
                raise RuntimeError("Explicit HIP inference requires a native AMD PyTorch device")
            free, total = torch.cuda.mem_get_info()
            ceiling = min(total, self.gpu_mib * 1024**2)
            weights = sum((path / name).stat().st_size for name in self.identity["checkpoint"]["sha256"]
                          if name.endswith(".safetensors"))
            if self.precision == "fp32":
                weights *= 2
            if min(free, ceiling) < weights + 256 * 1024**2:
                raise RuntimeError("Insufficient free VRAM or configured allocator ceiling for this model")
            torch.cuda.set_per_process_memory_fraction(ceiling / total)
            torch.cuda.reset_peak_memory_stats()
        try:
            self.processor = AutoProcessor.from_pretrained(path, local_files_only=True)
            self.network = Qwen3VLForConditionalGeneration.from_pretrained(
                path, local_files_only=True, use_safetensors=True,
                dtype=self.dtype, attn_implementation="sdpa",
            ).eval().to(self.device)
            if any(parameter.device.type != self.device for parameter in self.network.parameters()):
                raise RuntimeError("The contextual model was not placed fully on the requested device")
            self.sync()
        except torch.OutOfMemoryError as error:
            raise RuntimeError("Device allocator exhausted while loading the contextual model") from error
        self.load_s = perf_counter() - began

    def sync(self):
        if self.device == "cuda":
            self.torch.cuda.synchronize()

    def execution(self):
        if self.network is None:
            return {"executed_this_run": False}
        values = {"device": self.device, "load_s": self.load_s}
        if self.device == "cuda":
            values.update(device=self.torch.cuda.get_device_name(), hip=self.torch.version.hip,
                          peak_allocated_bytes=self.torch.cuda.max_memory_allocated(),
                          peak_reserved_bytes=self.torch.cuda.max_memory_reserved())
        return values

    def close(self):
        if self.network is not None:
            self.network = None
            if self.device == "cuda":
                self.torch.cuda.empty_cache()

    def generate(self, text, frames, images, max_new_tokens, check):
        from transformers import StoppingCriteria, StoppingCriteriaList

        self.load()
        check()
        began = perf_counter()
        content = []
        if self.mode == "images":
            for i, frame in enumerate(frames, 1):
                content += [{"type": "text", "text": f"Frame {i} at {frame['timestamp_s']:.3f}s:"},
                            {"type": "image"}]
            sources = {"images": images}
        else:
            content.append({"type": "video"})
            sources = {"videos": [video_pixels(images)], "video_metadata": [video_clock(frames)],
                       "do_sample_frames": False}
        content.append({"type": "text", "text": text})
        messages = [
            {"role": "system", "content": [{"type": "text", "text":
             "Describe visible evidence from the supplied sequence. Return the requested JSON only."}]},
            {"role": "user", "content": content},
        ]
        prompt = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.processor(text=[prompt], **sources, return_tensors="pt")
        width = inputs["input_ids"].shape[-1]
        if width > 4096:
            raise ValueError("Prepared multimodal prompt exceeds 4096 input tokens")
        processed = perf_counter()
        first = []
        sync = self.sync

        class Stop(StoppingCriteria):
            def __call__(self, _ids, _scores, **_kwargs):
                check()
                if not first:
                    sync()
                    first.append(perf_counter())
                return False

        try:
            tensors = {name: tensor.to(device=self.device, dtype=self.dtype) if tensor.is_floating_point()
                       else tensor.to(device=self.device) for name, tensor in inputs.items()}
            self.sync()
            uploaded = perf_counter()
            with self.torch.inference_mode():
                result = self.network.generate(
                    **tensors, do_sample=False, use_cache=True, max_new_tokens=max_new_tokens,
                    stopping_criteria=StoppingCriteriaList([Stop()]),
                )
            self.sync()
        except self.torch.OutOfMemoryError as error:
            raise RuntimeError("Context exceeded available device allocator memory") from error
        finished = perf_counter()
        tokens = result[0, width:].tolist()
        text = self.processor.decode(tokens, skip_special_tokens=True).strip()
        return text, {"preprocess_s": processed - began, "upload_s": uploaded - processed,
                      "prefill_and_first_token_s": (first[0] if first else finished) - uploaded,
                      "decode_s": finished - (first[0] if first else uploaded),
                      "input_tokens": width, "generated_tokens": len(tokens)}
