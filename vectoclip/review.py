"""Publish a self-contained, local-only review sheet for an analyzed source."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import av

from .engine import assert_unchanged, identify


def write_review(report_path, media, output, check):
    if output.suffix.lower() != ".html":
        raise ValueError("Review output must be an .html file")
    if output.resolve() in {report_path.resolve(), media.resolve()}:
        raise ValueError("Review output must differ from the source and report")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    if data.get("editorial_version") != 1:
        raise ValueError("Generate a discovery report before creating a review")
    digest, state = identify(media, check)
    if digest != data["source_sha256"]:
        raise ValueError("Local video contents differ from the discovery report")
    with av.open(str(media)) as container:
        offset = (max(0., (data["media"]["origin_us"] - container.start_time) / av.time_base)
                  if container.start_time is not None else 0.)
    def item(candidate):
        return {name: candidate[name] for name in ("id", "category", "start_s", "end_s", "original_start_s",
                                                   "original_end_s", "event_start_s", "event_end_s") if name in candidate}

    payload = {"name": media.name, "bytes": media.stat().st_size, "source_sha256": data["source_sha256"],
               "duration_s": data["media"]["duration_s"], "playback_offset_s": offset,
               "selected": [item(c) for c in data["candidates"]],
               "ranked": [item(c) for c in data["ranked"]],
               "editable": [item(c) for c in data.get("editable") or ()]}
    # Keep report data inert, including filenames containing HTML syntax.
    serialized = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False, encoding="utf-8", mode="w") as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_text(template.replace("__VECTOCLIP_REVIEW_DATA__", serialized), encoding="utf-8")
        check()
        assert_unchanged(media, state)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
