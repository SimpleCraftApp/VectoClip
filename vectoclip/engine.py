"""Project orchestration, persistent recovery and structured result publication."""
from pathlib import Path
from time import perf_counter
import hashlib
import json

import av

from stage0 import atomic_json, peak_ram
from .audio import analyze_audio
from .media import analyze_video, analysis_transform, probe, SECOND
from .retrieval import rank_context
from .scoring import rank
from .storage import CacheError, json_string, key, read_checkpoint, resolve


class SourceChanged(ValueError):
    """The source changed during an analysis."""


def source_state(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino


def identify(path, check):
    state = source_state(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            check()
            digest.update(block)
    assert_unchanged(path, state)
    return digest.hexdigest(), state


def assert_unchanged(path, state):
    try:
        unchanged = source_state(path) == state
    except FileNotFoundError:
        unchanged = False
    if not unchanged:
        raise SourceChanged("Source changed during analysis; retry with stable media")


def get_job(connection, job_id):
    return connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()


def set_state(connection, job_id, state, error=None):
    with connection:
        connection.execute("UPDATE jobs SET state=?, error=? WHERE id=?", (state, error, job_id))


def invalidate(connection, job_id):
    with connection:
        for table in ("frames", "scenes", "audio", "results"):
            connection.execute(f"DELETE FROM {table} WHERE job=?", (job_id,))
        connection.execute("""UPDATE jobs SET checkpoint=NULL, duration=NULL, video_execution=NULL,
                           video_done=0, audio_done=0, audio_info=NULL, media=NULL, state='queued',
                           error=NULL WHERE id=?""", (job_id,))


def publish(connection, job, provider, output, ranking, check, report, run, start):
    ranking_started = perf_counter()
    check()
    report("ranking", 0, job["duration"])
    cached = validated_checkpoint(connection, job)
    if len(ranking) > 5:
        options, candidates = rank_context(connection, job, provider, *ranking[:5], check, ranking[5])
    else:
        options, candidates = rank(connection, job, provider, *ranking, check)
    audio = json.loads(job["audio_info"]) if job["audio_done"] else {"state": "not_analyzed"}
    result = {
        "schema_version": 1, "job_id": job["id"], "source_sha256": job["source"],
        "media": dict(json.loads(job["media"]), duration_s=job["duration"] / SECOND),
        "analysis": json.loads(job["config"]), "model": provider.signature,
        "video_execution": json.loads(job["video_execution"]), "current_execution": provider.evidence(),
        "audio": audio, "search": options, "samples": cached["samples"], "candidates": candidates,
        "relevance_kind": "weighted cosine margin", "peak_process_ram_bytes": peak_ram(),
        "checkpoint_metrics": {name: cached[name] for name in
                               ("frames", "decode_s", "sampling_s", "preprocess_s", "inference_s")},
        "run": dict(run, ranking_s=perf_counter() - ranking_started,
                    model_setup_s=provider.setup_s, elapsed_s=perf_counter() - start),
    }
    if options["algorithm"] == 2:
        result["handoff_version"] = 1
    check()
    # The DB is the authoritative result. An interrupted export leaves a valid
    # result in the DB and the previous external file intact.
    durable = dict(result)
    durable.pop("run")
    durable.pop("current_execution")
    durable.pop("peak_process_ram_bytes")
    stored_at = perf_counter()
    with connection:
        connection.execute("INSERT OR REPLACE INTO results VALUES (?, ?, ?)",
                           (job["id"], key({"search": options, "audio": audio["state"]}), json_string(durable)))
        connection.execute("UPDATE jobs SET state='complete', error=NULL WHERE id=?", (job["id"],))
    result["run"]["result_storage_s"] = perf_counter() - stored_at
    atomic_json(output, result)
    report("complete", job["duration"], job["duration"], candidates=len(candidates))
    return result


def validated_checkpoint(connection, job):
    cached = read_checkpoint(job["checkpoint"])
    observed = connection.execute("SELECT COUNT(*) FROM frames WHERE job=?", (job["id"],)).fetchone()[0]
    if cached["samples"] != observed:
        raise CacheError("Stored sample count differs from checkpoint")
    return cached


def analyze(connection, source, config, provider, analyze_sound, ranking, output, check, report):
    start = perf_counter()
    source = source.resolve(strict=True)
    report("identify", 0, None)
    source_hash, initial = identify(source, check)
    config = dict(config, av=av.__version__, media_algorithm=2)
    media = probe(source, config["video_stream"])
    transform = analysis_transform(source, media["video_stream"], check)
    if transform:
        config["display_transform"] = transform
        media["display_transform"] = transform
    job_id = key({"source": source_hash, "analysis": config, "provider": provider.signature})
    with connection:
        connection.execute("""INSERT INTO jobs(id,path,source,config,provider) VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(id) DO UPDATE SET path=excluded.path""",
                           (job_id, str(source), source_hash, json_string(config),
                            json_string(provider.signature)))
    report("job", 0, None, job_id=job_id)
    for attempt in range(2):
        job = get_job(connection, job_id)
        if (job["video_done"] and media["codec"] == "theora" and
                "avcodec_send_packet()" in (json.loads(job["media"]).get("decode_failure") or "")):
            invalidate(connection, job_id)
            job = get_job(connection, job_id)
        set_state(connection, job_id, "running")
        run = {"video_cache_hit": bool(job["video_done"]), "audio_cache_hit": bool(job["audio_done"]),
               "resumed": bool(job["checkpoint"] and not job["video_done"]),
               "rebuilt_cache": bool(attempt), "new_visual_samples": 0}
        try:
            samples_before = validated_checkpoint(connection, job)["samples"] if job["checkpoint"] else 0
            if not job["video_done"]:
                began = perf_counter()
                checkpoint_storage_s = analyze_video(connection, job_id, source, dict(media), config,
                                                     provider, check, report, job["checkpoint"])
                job = get_job(connection, job_id)
                run.update(video_s=perf_counter() - began, checkpoint_storage_s=checkpoint_storage_s,
                           new_visual_samples=read_checkpoint(job["checkpoint"])["samples"] - samples_before)
            assert_unchanged(source, initial)
            if analyze_sound and not job["audio_done"]:
                began = perf_counter()
                analyze_audio(connection, job_id, source, json.loads(job["media"]), job["duration"],
                              check, report)
                job = get_job(connection, job_id)
                run["audio_s"] = perf_counter() - began
            assert_unchanged(source, initial)
            effective_ranking = ranking if analyze_sound else (
                ranking[0], {"full": "temporal", "audio": "visual"}.get(ranking[1], ranking[1]), *ranking[2:])
            return publish(connection, job, provider, output, effective_ranking, check, report, run, start)
        except KeyboardInterrupt:
            set_state(connection, job_id, "canceled")
            raise
        except SourceChanged as error:
            invalidate(connection, job_id)
            set_state(connection, job_id, "failed", str(error))
            raise
        except CacheError as error:
            invalidate(connection, job_id)
            report("cache_rebuild", 0, None, reason=str(error))
            if attempt:
                set_state(connection, job_id, "failed", str(error))
                raise
        except Exception as error:
            set_state(connection, job_id, "failed", str(error))
            raise
    raise RuntimeError("Cache recovery did not complete")


def rerank(connection, prefix, provider_factory, ranking, output, check, report):
    start = perf_counter()
    job = resolve(connection, prefix)
    if not job["video_done"]:
        raise ValueError("Video analysis is incomplete; rerun analyze to resume the job")
    provider = provider_factory(json.loads(job["provider"]))
    if provider.signature != json.loads(job["provider"]):
        raise ValueError("The current model/runtime differs from this job; analyze with the pinned environment")
    if output.resolve() == Path(job["path"]).resolve():
        raise ValueError("Output must differ from the source video")
    try:
        return publish(connection, job, provider, output, ranking, check, report,
                       {"video_cache_hit": True, "audio_cache_hit": bool(job["audio_done"]),
                        "resumed": False, "rebuilt_cache": False, "new_visual_samples": 0},
                       start)
    except CacheError as error:
        invalidate(connection, job["id"])
        raise ValueError("Corrupted embeddings invalidated; run analyze to rebuild") from error
