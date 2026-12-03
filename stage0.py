"""VectoClip transcript-free semantic retrieval research CLI."""
import argparse
import ctypes
import hashlib
import json
import os
import platform
import signal
import sys
from pathlib import Path
from time import perf_counter

import av
import numpy as np
from PIL import Image

MODEL = "openai/clip-vit-base-patch32"
PROMPTS = [
    "a powerful hero making a dramatic entrance",
    "a fast action fight with characters in combat",
    "a quiet emotional moment with a sad character",
    "an epic cinematic landscape or dramatic spectacle",
    "an ordinary room with everyday objects",
]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(download, repository=MODEL, lock=None):
    from huggingface_hub import hf_hub_download, snapshot_download

    lock = lock or Path(__file__).with_name("model-lock.json")
    checksums = json.loads(lock.read_text(encoding="utf-8"))
    path = Path(snapshot_download(
        repository, revision=checksums["revision"], allow_patterns=list(checksums["sha256"]),
        local_files_only=not download, token=False,
    ))
    for name, expected in checksums["sha256"].items():
        file = path / name
        if file.is_file() and digest(file) == expected:
            continue
        if download:
            refreshed = Path(hf_hub_download(repository, name, revision=checksums["revision"],
                                             force_download=True, token=False))
            if digest(refreshed) == expected:
                continue
        raise ValueError(f"Invalid model file: {name}. Run the explicit model download to repair it.")
    return path, checksums


def atomic_json(path, value):
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp",
                                     mode="w", encoding="utf-8") as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, indent=2, allow_nan=False)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def peak_ram():
    if sys.platform != "win32":
        import resource
        scale = 1 if sys.platform == "darwin" else 1024
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in
            ("peak", "working", "peak_paged", "paged", "peak_nonpaged",
             "nonpaged", "pagefile", "peak_pagefile")
        ]

    counters = Counters()
    counters.size = ctypes.sizeof(counters)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    if ctypes.windll.psapi.GetProcessMemoryInfo(
        wintypes.HANDLE(process()), ctypes.byref(counters), counters.size
    ):
        return counters.peak
    return None


class Clip:
    def __init__(self, path, backend, precision, prompts, *, siglip=False):
        import torch
        from transformers import CLIPModel, CLIPProcessor

        self.torch = torch
        self.backend = backend
        if backend != "cpu":
            if not torch.cuda.is_available() or (backend == "hip") != bool(torch.version.hip):
                raise RuntimeError(f"Requested {backend} runtime is unavailable")
            torch.cuda.reset_peak_memory_stats()
        self.device = "cpu" if backend == "cpu" else "cuda"
        self.dtype = torch.float16 if precision == "fp16" else torch.float32
        self.siglip = siglip
        if siglip:
            from transformers import AutoModel, AutoProcessor
            self.processor = AutoProcessor.from_pretrained(path, local_files_only=True)
            self.model = AutoModel.from_pretrained(path, local_files_only=True, use_safetensors=True)
        else:
            self.processor = CLIPProcessor.from_pretrained(path, local_files_only=True)
            self.model = CLIPModel.from_pretrained(path, local_files_only=True,
                                                  use_safetensors=False, weights_only=True)
        self.model = self.model.eval().to(device=self.device, dtype=self.dtype)
        self.text = self.text_features(prompts) if prompts else None

    def text_features(self, prompts):
        with self.torch.inference_mode():
            if self.siglip:
                # This fixed-resolution checkpoint requires 64 text tokens.
                tokens = self.processor(text=[prompt.lower() for prompt in prompts],
                                        return_tensors="pt", padding="max_length",
                                        truncation=True, max_length=64)
            else:
                tokens = self.processor(text=prompts, return_tensors="pt", padding=True,
                                        truncation=True, max_length=77)
            features = self.model.get_text_features(**tokens.to(self.device))
            result = self.normalize(features)
            self.sync()
            return result

    def normalize(self, features):
        if hasattr(features, "pooler_output"):
            features = features.pooler_output
        if features.device.type != self.device:
            raise RuntimeError("Model output is on the wrong device")
        return self.torch.nn.functional.normalize(features.float(), dim=-1)

    def sync(self):
        if self.device == "cuda":
            self.torch.cuda.synchronize()

    def score(self, images):
        return self._encode_images(images, self.text)

    def image_embeddings(self, images):
        return self._encode_images(images, None)

    def _encode_images(self, images, text):
        start = perf_counter()
        pixels = self.processor(images=images, return_tensors="pt")["pixel_values"]
        preprocessing = perf_counter() - start
        with self.torch.inference_mode():
            features = self.model.get_image_features(
                pixels.to(device=self.device, dtype=self.dtype))
            features = self.normalize(features)
            scores = (features @ text.T if text is not None else features).cpu().numpy()
            self.sync()
        if not np.isfinite(scores).all():
            raise RuntimeError("Non-finite model scores")
        return scores, preprocessing, perf_counter() - start - preprocessing

    def evidence(self):
        return {
            "backend": self.backend, "torch": self.torch.__version__,
            "hip": self.torch.version.hip, "cuda": self.torch.version.cuda,
            "device": (self.torch.cuda.get_device_name() if self.device == "cuda"
                       else (platform.processor() or "CPU")),
            "peak_torch_allocated_bytes": (self.torch.cuda.max_memory_allocated()
                                           if self.device == "cuda" else None),
            "peak_torch_reserved_bytes": (self.torch.cuda.max_memory_reserved()
                                          if self.device == "cuda" else None),
        }


def analyze(path, model, prompts, interval, batch, top, cut_threshold):
    start = perf_counter()
    timing = dict(decode_s=0.0, sampling_s=0.0, preprocess_s=0.0, inference_s=0.0)
    images, pending, winners = [], [], []
    prev = None
    origin = None
    last = None
    scene_start = 0.0
    scene_id = 0
    last_sample = float("-inf")
    seen = 0
    boundaries = [0.0]

    def flush():
        nonlocal seen
        if not images:
            return
        scores, preprocess, inference = model.score(images)
        timing["preprocess_s"] += preprocess
        timing["inference_s"] += inference
        for (timestamp, scope, motion), row in zip(pending, scores, strict=True):
            seen += 1
            # The last prompt is the ordinary-scene reference.
            best = int(row[:-1].argmax())
            winners.append({
                "scene": scope, "timestamp_s": timestamp,
                "prompt": prompts[best], "cosine": float(row[best]),
                "ordinary_cosine": float(row[-1]),
                "relevance": float(row[best] - row[-1]), "frame_delta": motion,
                "prompt_cosines": dict(zip(prompts, map(float, row), strict=True)),
            })
            winners.sort(key=lambda item: (-item["relevance"], item["timestamp_s"]))
            del winners[top * 8:]
        images.clear()
        pending.clear()

    with av.open(str(path)) as container:
        stream = next(iter(container.streams.video), None)
        if stream is None:
            raise ValueError("Input contains no video stream")
        metadata = {"codec": stream.codec_context.name, "width": stream.width,
                    "height": stream.height, "has_audio": bool(container.streams.audio)}
        frames = iter(container.decode(stream))
        while True:
            tick = perf_counter()
            frame = next(frames, None)
            timing["decode_s"] += perf_counter() - tick
            if frame is None:
                break
            if frame.time is None:
                raise ValueError("Video frame has no presentation timestamp")
            tick = perf_counter()
            if origin is None:
                origin = frame.time
            timestamp = frame.time - origin
            if last is not None and timestamp < last:
                raise ValueError("Video presentation timestamps moved backwards")
            last = timestamp
            thumb = frame.reformat(width=48, height=27, format="rgb24").to_ndarray()
            motion = float(np.abs(thumb.astype(np.int16) - prev).mean() / 255) if prev is not None else 0.0
            prev = thumb.astype(np.int16)
            cut = motion >= cut_threshold and timestamp - scene_start >= 0.35
            if cut:
                scene_start = timestamp
                scene_id += 1
                boundaries.append(timestamp)
            if cut or timestamp - last_sample >= interval:
                rgb = frame.reformat(
                    width=max(1, round(frame.width * min(1, 384 / max(frame.width, frame.height)))),
                    height=max(1, round(frame.height * min(1, 384 / max(frame.width, frame.height)))),
                    format="rgb24")
                images.append(Image.fromarray(rgb.to_ndarray()))
                pending.append((timestamp, scene_id, motion))
                last_sample = timestamp
            timing["sampling_s"] += perf_counter() - tick
            if len(images) >= batch:
                flush()
        if last is None:
            raise ValueError("No video frames decoded")
        tail = float(frame_duration(stream))
        duration = last + tail
        flush()

    scene_ends = boundaries[1:] + [duration]
    candidates = []
    for item in winners:
        scope = item["scene"]
        timestamp = item["timestamp_s"]
        begin = max(boundaries[scope], timestamp - 1.0)
        end = min(scene_ends[scope], timestamp + 1.5)
        if any(begin < other["end_s"] and end > other["start_s"] for other in candidates):
            continue
        candidates.append(dict(item, start_s=begin, end_s=end))
        if len(candidates) == top:
            break
    return {"media": dict(metadata, duration_s=duration, timestamp_origin_s=origin),
            "scene_starts_s": boundaries, "samples": seen, "candidates": candidates,
            "processing_s": perf_counter() - start, "timing": timing}


def frame_duration(stream):
    return 1 / stream.average_rate if stream.average_rate else 1 / 30


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, nargs="?")
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument("--backend", choices=["cpu", "hip", "cuda"], default="cpu")
    parser.add_argument("--precision", choices=["fp32", "fp16"], default="fp32")
    parser.add_argument("--prompt", action="append")
    parser.add_argument("--interval", type=float, default=0.75)
    parser.add_argument("--cut-threshold", type=float, default=0.25)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("runs/result.json"))
    args = parser.parse_args()
    if args.video is None and not args.download_model:
        parser.error("provide a video or --download-model")
    if not (0 < args.interval < float("inf") and 0 < args.cut_threshold <= 1 and
            1 <= args.batch <= 32 and 1 <= args.top <= 1000 and args.repeat >= 1):
        parser.error("invalid sampling, cut, batch, top or repeat setting")
    if args.backend == "cpu" and args.precision == "fp16":
        parser.error("use fp32 with the CPU baseline")
    if args.video and args.output.resolve() == args.video.resolve():
        parser.error("the output path must differ from the video path")
    start = perf_counter()
    path, manifest = snapshot(args.download_model)
    if args.video is None:
        print(path)
        return
    prompts = [prompt for prompt in dict.fromkeys([*PROMPTS, *(args.prompt or [])])
               if prompt != PROMPTS[-1]] + PROMPTS[-1:]
    model = Clip(path, args.backend, args.precision, prompts)
    setup_s = perf_counter() - start
    runs = []
    for index in range(args.repeat):
        result = analyze(args.video, model, prompts, args.interval, args.batch,
                         args.top, args.cut_threshold)
        result.update(
            mode="cold" if index == 0 else "warm",
            total_s=result["processing_s"] + (setup_s if index == 0 else 0),
            peak_process_ram_bytes=peak_ram(), execution=model.evidence(),
        )
        result["video_seconds_per_wall_second"] = result["media"]["duration_s"] / result["total_s"]
        runs.append(result)
    atomic_json(args.output, {
        "schema_version": 1, "model": MODEL, "model_manifest": manifest,
        "precision": args.precision, "setup_s": setup_s, "prompts": prompts,
        "settings": {"interval_s": args.interval, "batch": args.batch,
                     "top": args.top, "cut_threshold": args.cut_threshold},
        "host": platform.platform(), "runs": runs,
    })


def interrupt(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        print("Analysis canceled.", file=sys.stderr)
        raise SystemExit(130)
