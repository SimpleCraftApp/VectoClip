"""Inference provider contract and verified CLIP implementation."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter
from typing import Protocol
import json

import numpy as np
from PIL import Image

from stage0 import Clip, MODEL, snapshot


class Provider(Protocol):
    signature: dict
    setup_s: float

    def images(self, images: list[Image.Image]) -> tuple[np.ndarray, float, float]: ...
    def texts(self, prompts: list[str]) -> np.ndarray: ...
    def evidence(self) -> dict: ...


class ClipProvider:
    def __init__(self, backend, precision, threads):
        self.backend = backend
        self.precision = precision
        self.threads = threads
        lock = Path(__file__).resolve().parent.parent / "model-lock.json"
        try:
            torchvision = version("torchvision")
        except PackageNotFoundError:
            torchvision = None
        self.signature = {
            "model": MODEL, "checkpoint": json.loads(lock.read_text(encoding="utf-8")),
            "backend": backend, "precision": precision, "dimension": 512,
            "torch": version("torch"), "transformers": version("transformers"),
            "pillow": version("pillow"), "torchvision": torchvision,
        }
        self.model = None
        self.setup_s = 0.0

    def load(self):
        if self.model is None:
            import torch

            start = perf_counter()
            torch.set_num_threads(self.threads)
            path, _ = snapshot(False)
            self.model = Clip(path, self.backend, self.precision, [])
            self.setup_s = perf_counter() - start
        return self.model

    def images(self, images):
        return self.load().image_embeddings(images)

    def texts(self, prompts):
        return self.load().text_features(prompts).cpu().numpy()

    def evidence(self):
        if self.model is None:
            return {"executed_this_run": False}
        return dict(self.model.evidence(), image_processor=self.model.processor.image_processor.backend)
