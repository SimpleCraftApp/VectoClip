"""Versioned local desktop adapter for the existing command-line worker."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import os
import shutil
import struct
import sys
from uuid import uuid4

from stage0 import atomic_json
from . import __main__ as cli
from .engine import identify
from . import editorial_project
from .export_media import interval
from .provider import model_snapshot
from .storage import writer_lock


STORAGE = ("project_home", "model_cache", "runtime_cache", "temporary", "thumbnails", "proxies", "exports")
CATEGORIES = ("auto", "aura", "action", "emotional", "cinematic", "custom")


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def path_of(value):
    path = Path(value)
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
        raise ValueError("Choose an absolute path on a local drive.")
    return path.resolve()


class Desktop:
    def __init__(self, data, cancel):
        self.data, self.cancel = data, cancel
        self.data.mkdir(parents=True, exist_ok=True)
        self.preferences = data / "settings.json"
        self.recents = data / "recent.json"
        self.settings = read(self.preferences, {})
        self.progress = cli.Control.report
        cli.Control.check = lambda _: self.check()

    def check(self):
        if self.cancel.exists():
            raise KeyboardInterrupt

    def invoke(self, *args):
        self.check()
        old = sys.argv
        sys.argv = ["vectoclip", *map(str, args)]
        try:
            with redirect_stdout(StringIO()) as output:
                cli.main()
            return json.loads(output.getvalue())
        finally:
            sys.argv = old

    def config(self, project=None):
        config = self.data / "worker.json"
        keys = ("ffmpeg", "ffprobe", *STORAGE[1:])
        values = {key: str(path_of(self.settings[key])) for key in keys if self.settings.get(key)}
        if project:
            values["project"] = str(self.files(project) / "analysis.sqlite3")
        atomic_json(config, values)
        return ("--media-config", config)

    def files(self, project):
        directory = path_of(project).with_suffix(".data")
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def project(self, path):
        if not str(path).lower().endswith(".vclip.json"):
            raise ValueError("Choose a .vclip.json project.")
        project = read(path_of(path))
        if not isinstance(project, dict) or project.get("version") != 1:
            raise ValueError("This project is missing or uses a different version.")
        return project

    def remember(self, path):
        recent = [item for item in read(self.recents, []) if item != str(path)]
        atomic_json(self.recents, [str(path), *recent][:24])

    def view(self, path, project):
        editor = project.get("editor") or editorial_project.editor_state({"edits": project.get("edits", [])})
        result = dict(project, path=str(path), missing=not path_of(project["source"]).is_file(), editor=editor)
        report = self.files(path) / "discovery.json"
        if report.exists():
            result["discovery"] = read(report)
        result["_assets"] = [project["source"], *([project["thumbnail"]] if project.get("thumbnail") else [])]
        return result

    def probe(self, source):
        result = self.invoke(*self.config(), "media-probe", source)
        if result["decode"]["state"] != "first_frame_verified":
            raise ValueError(result["decode"]["error"])
        return result

    def open_project(self, operation, request):
        path = path_of(request["project"])
        if operation == "new":
            if not path.name.endswith(".vclip.json"):
                path = path.with_name(path.name + ".vclip.json")
            if path.exists():
                raise FileExistsError("Choose a new project file.")
            source = path_of(request["source"])
            info = self.probe(source)
            digest, stamp = identify(source, self.check)
            thumbnail = self.invoke(*self.config(path), "preview", source, "--time", "0")
            project = {"version": 1, "source": str(source), "source_sha256": digest, "probe": info,
                       "thumbnail": thumbnail["path"], "edits": [], "options": {}, "source_state": list(stamp)}
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                json.dump(project, stream, allow_nan=False)
        else:
            project = self.project(path)
            if operation == "relink":
                source = path_of(request["source"])
                digest, stamp = identify(source, self.check)
                if digest != project["source_sha256"]:
                    raise ValueError("Choose the original video or an identical copy to preserve cached edits.")
                project["source"] = str(source)
                project["source_state"] = list(stamp)
                atomic_json(path, project)
        self.remember(path)
        return self.view(path, project)

    def job(self, op, path, project, request):
        options = request["options"]
        category = options.get("category", "auto")
        if category not in CATEGORIES:
            raise ValueError("Choose an available highlight category.")
        search = ["--category", category]
        if category == "custom":
            prompt = options.get("prompt", "").strip()
            if not prompt or len(prompt) > 500:
                raise ValueError("Enter a search description of up to 500 characters.")
            search += ["--prompt=" + prompt]
        source = project["source"]
        base = self.config(path)
        files = self.files(path)
        visual, discovery = files / "visual.json", files / "discovery.json"
        project["options"] = options
        atomic_json(path, project)

        def progress(stage, current, total, **details):
            if stage == "job" and details.get("job_id"):
                project["analysis_id"] = details["job_id"]
                atomic_json(path, project)
            self.progress(stage, current, total, **details)

        cli.Control.report = staticmethod(progress)
        if op == "search" and project.get("analysis_id"):
            self.invoke(*base, "rank", project["analysis_id"], *search, "--top", "500", "--output", visual)
        else:
            if identify(Path(source), self.check)[0] != project["source_sha256"]:
                raise ValueError("The source changed. Relink the original or create a new project.")
            backend = options.get("backend", "auto")
            if backend == "auto":
                import torch
                backend = "hip" if torch.version.hip and torch.cuda.is_available() else "cpu"
            self.invoke(*base, "analyze", source, *search, "--video-stream", project["probe"]["video_stream"],
                        "--quality", "fast", "--backend", backend, "--precision", "fp16" if backend == "hip" else "fp32",
                        "--top", "500", "--output", visual, *(["--collect-audio"] if options.get("audio") else []))
        args = ["--mode", "multimodal" if options.get("audio") else "temporal",
                "--sensitivity", options.get("sensitivity", "medium"), "--max-clips", options.get("limit", 12),
                "--min-duration", options.get("minimum", 2), "--max-duration", options.get("maximum", 12)]
        if options.get("budget"):
            args += ["--budget-seconds", options["budget"]]
        context_warning = None
        if options.get("context") and category == "auto":
            plan, review = files / "context-plan.json", files / "context.json"
            visual_backend = read(visual)["model"]["backend"]
            try:
                self.invoke(*base, "context-plan", visual, "--max-candidates", 4, "--output", plan)
                self.invoke(*base, "context-analyze", plan, source, "--cache", files / "context.sqlite3",
                            "--backend", visual_backend, "--precision", "bf16" if visual_backend == "hip" else "fp32",
                            "--max-candidates", 4, "--max-new-tokens", 160, "--output", review)
                args += ["--context-report", review]
            except (ValueError, RuntimeError, OSError) as error:
                context_warning = str(error)
        self.invoke(*base, "discover", visual, *args, "--output", discovery)
        return dict(self.view(path, project), context_warning=context_warning)

    def diagnostics(self):
        import av
        import torch
        cli.media_cli.configure(type("Args", (), {"media_config": self.config()[1], "project": None})())
        try:
            model_snapshot("clip", False)
            model = "Verified cached CLIP checkpoint"
        except (ValueError, RuntimeError, OSError) as error:
            model = str(error)
        return {"python": sys.executable, "version": sys.version.split()[0], "x64": struct.calcsize("P") == 8,
                "av": av.__version__, "torch": torch.__version__, "cpu": True,
                "hip": bool(torch.version.hip and torch.cuda.is_available()), "model": model,
                "tools": {name: self.settings.get(name) or shutil.which(name) for name in ("ffmpeg", "ffprobe")},
                "drives": {key: shutil.disk_usage(path_of(value).anchor).free for key, value in self.settings.items()
                           if key in STORAGE and value}}

    def run(self, request):
        op = request["operation"]
        if op == "settings":
            return {"settings": self.settings}
        if op == "save_settings":
            keys = {"python", "ffmpeg", "ffprobe", "theme", "startup", "language", "backend", *STORAGE}
            values = request["settings"]
            if values.keys() - keys:
                raise ValueError("Unknown desktop setting.")
            for key in (*STORAGE, "python", "ffmpeg", "ffprobe"):
                if values.get(key):
                    path_of(values[key])
            atomic_json(self.preferences, values)
            return {"settings": values}
        if op == "diagnostics":
            return self.diagnostics()
        if op == "capabilities":
            return self.invoke(*self.config(), "media-capabilities")
        if op == "recent":
            projects = []
            for path in read(self.recents, []):
                try:
                    project = self.project(path)
                    source = project.get("source")
                    if not isinstance(source, str):
                        continue
                    projects.append({
                        "path": path,
                        "source": source,
                        "thumbnail": project.get("thumbnail"),
                        "duration_s": (project.get("probe") or {}).get("duration_s"),
                        "missing": not path_of(source).is_file(),
                    })
                except (ValueError, OSError):
                    continue
            return {"projects": projects, "_assets": [p["thumbnail"] for p in projects if p["thumbnail"]]}
        if op == "forget":
            atomic_json(self.recents, [p for p in read(self.recents, []) if p != request["project"]])
            return {}
        if op == "probe":
            return self.probe(path_of(request["source"]))
        if op in ("new", "open", "relink"):
            return self.open_project(op, request)
        if op in ("storage", "clean") and not request.get("project"):
            return self.invoke(*self.config(), "media-storage", *(["--clean-temporary"] if op == "clean" else []))
        path = path_of(request["project"])
        project = self.project(path)
        source = project["source"]
        base = self.config(path)
        if op in ("analyze", "search"):
            return self.job(op, path, project, request)
        if op == "analysis_status":
            return {"jobs": self.invoke(*base, "status")} if (self.files(path) / "analysis.sqlite3").exists() else {"jobs": []}
        if op == "timeline_preview":
            config_args = type("Args", (), {"media_config": base[1], "project": None})()
            media_settings = cli.media_cli.configure(config_args)
            return editorial_project.window(project, request, self.files(path), media_settings, self.check)
        if op == "frame_step":
            return editorial_project.step(project, request["position"], request.get("backward", False), self.check)
        if op in ("thumbnail", "proxy"):
            flags = ["--time", request.get("time", 0)] if op == "thumbnail" else [
                "--proxy", "--start", request["start"], "--end", request["end"]]
            result = self.invoke(*base, "preview", source, "--video-stream", project["probe"]["video_stream"], *flags)
            return dict(result, _assets=[result["path"]])
        if op == "save_edits":
            state = editorial_project.editor_state(request.get("editor", {"edits": request.get("edits", [])}),
                                                    project["probe"].get("duration_s"))
            project["editor"] = state
            project["edits"] = state["edits"]
            atomic_json(path, project)
            return {}
        if op == "feedback":
            target = path_of(request["output"])
            if target.suffix.lower() != ".json":
                raise ValueError("Use a new .json file for evaluation records.")
            project["editor"] = project.get("editor", {"edits": project.get("edits", [])})
            files = self.files(path)
            result = editorial_project.feedback(project, read(files / "discovery.json", {}), read(files / "visual.json", {}))
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)
            return {"path": str(target), "count": len(result["decisions"])}
        if op == "export":
            destination = path_of(request["destination"])
            extension = request["extension"]
            if extension not in (".mp4", ".mkv", ".mov", ".webm", ".avi", ".ts"):
                raise ValueError("Choose a supported export container.")
            clips = request["clips"]
            cuts = [interval(c["start_s"], c["end_s"]) for c in clips]
            groups = [cuts] if request.get("montage") else [[cut] for cut in cuts]
            unique = uuid4().hex[:8]
            plan = {"schema_version": 1, "source_sha256": project["source_sha256"],
                    "video_stream": project["probe"]["video_stream"], "profile": request["profile"],
                    "items": [{"output": str(destination / (editorial_project.output_name(
                        request.get("template"), path.name[:-len(".vclip.json")],
                        "montage" if request.get("montage") else clips[i].get("name"), i + 1, unique)
                        + extension)), "clips": group} for i, group in enumerate(groups)]}
            plan_path = self.files(path) / "export-plan.json"
            atomic_json(plan_path, plan)
            job = self.invoke(*base, "export-enqueue", source, plan_path)
            self.progress("export_queued", 0, None, job_id=job["id"])
            return self.invoke(*base, "export-run", job["id"])
        if op == "export_status":
            return self.invoke(*base, "export-status", *([request["job"]] if request.get("job") else []))
        if op == "export_resume":
            return self.invoke(*base, "export-run", request["job"], "--resume")
        if op == "open_folder":
            result = self.invoke(*base, "export-status", request["job"])
            os.startfile(str(Path(result["items"][0]["output"]).parent))
            return {}
        if op in ("storage", "clean"):
            return self.invoke(*base, "media-storage", *(["--clean-temporary"] if op == "clean" else []))
        raise ValueError("Unsupported desktop operation.")


def main():
    if sys.version_info[:2] != (3, 12):
        raise ValueError("Select Python 3.12 for the current inference environment.")
    contents = sys.stdin.buffer.read(2_000_001)
    if len(contents) > 2_000_000:
        raise ValueError("Desktop request exceeds the size limit.")
    desktop = Desktop(Path(sys.argv[1]), Path(sys.argv[2]))
    with writer_lock(desktop.data / "desktop-worker.lock"):
        result = desktop.run(json.loads(contents))
    print(json.dumps({"schema_version": 1, **result}, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
