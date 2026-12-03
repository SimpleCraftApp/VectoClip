"""Inference provider contract and verified CLIP implementation."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter
from typing import Protocol
import json

import numpy as np
from PIL import Image

from stage0 import Clip, MODEL, snapshot

SIGLIP = "google/siglip2-base-patch16-224"
MODELS = {"clip": MODEL, "siglip2": SIGLIP}


def checkpoint_path(model):
    name = "siglip2-lock.json" if model == "siglip2" else "model-lock.json"
    return Path(__file__).resolve().parent.parent / name


def model_snapshot(model, download):
    return snapshot(download, MODELS[model], checkpoint_path(model))


class Provider(Protocol):
    signature: dict
    setup_s: float

    def images(self, images: list[Image.Image]) -> tuple[np.ndarray, float, float]: ...
    def texts(self, prompts: list[str]) -> np.ndarray: ...
    def evidence(self) -> dict: ...


class ClipProvider:
    def __init__(self, backend, precision, threads, model="clip"):
        self.backend = backend
        self.precision = precision
        self.threads = threads
        self.family = model
        try:
            torchvision = version("torchvision")
        except PackageNotFoundError:
            torchvision = None
        self.signature = {
            "model": MODELS[model],
            "checkpoint": json.loads(checkpoint_path(model).read_text(encoding="utf-8")),
            "backend": backend, "precision": precision,
            "dimension": 768 if model == "siglip2" else 512,
            "torch": version("torch"), "transformers": version("transformers"),
            "pillow": version("pillow"), "torchvision": torchvision,
        }
        if model == "siglip2":
            self.signature["embedding_recipe"] = "fixed-224/lowercase-pad64/fp32-normalize/v1"
        self.model = None
        self.setup_s = 0.0

    def load(self):
        if self.model is None:
            import torch

            start = perf_counter()
            torch.set_num_threads(self.threads)
            path, _ = model_snapshot(self.family, False)
            self.model = Clip(path, self.backend, self.precision, [], siglip=self.family == "siglip2")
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


def restore_provider(meta, threads):
    model = next((alias for alias, name in MODELS.items() if name == meta["model"]), None)
    if model is None:
        raise ValueError("This project's visual model is unavailable")
    return ClipProvider(meta["backend"], meta["precision"], threads, model)
