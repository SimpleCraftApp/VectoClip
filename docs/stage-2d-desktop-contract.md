# Desktop worker contract, version 1

Invoke `python -m vectoclip` with local paths passed as separate arguments. Launch it as a child process with a distinct stdout and stderr. New media commands emit one JSON result on stdout with `schema_version: 1`. Queue listing and queue draining return `jobs`. Existing analysis, rank, status, discover and review keep their previous report contracts. Progress events on stderr contain `stage`, `processed_s`, `total_s` and optional `job_id` and `item`. Failures exit 1 with a diagnostic. Cooperative cancellation exits 130. On Windows the shell can send CTRL_BREAK to a worker started in its own process group. `export-cancel` also persists a cancellation request from another process.

| Operation | Worker command and response |
|---|---|
| Probe or import | `media-probe SOURCE [--video-stream N]` returns `decode`, source duration, video index, container, color and stream inventory. Persist the chosen stream index alongside the local source path. |
| Start or resume analysis | `analyze SOURCE --video-stream N --output ANALYSIS.json`. Reissuing the same settings resumes an existing checkpoint. Read `job_id` from the progress stream. |
| Cancel analysis and query project | Signal the child worker. `status [JOB]` reads persistent analysis state. The `--project` path selects the existing SQLite project. |
| Retrieve candidates | `discover ANALYSIS.json --output DISCOVERY.json` returns `ranked`, `editable` and selected `candidates`. Each candidate has a stable ID within the report. |
| Edit timestamps and build a plan | `clip-plan DISCOVERY.json --candidate ID --adjust START END`. Repeat candidates and overrides in order. Use `--boundary original`, `refined` or `edited --review REVIEW.json`. For a montage add `--montage`. |
| Seek or preview | `preview SOURCE --time SECONDS` returns the first decoded frame at or after that time. `preview SOURCE --proxy --start START --end END` returns a lightweight file, an interval and a timestamp mapping. |
| Start exports | `export SOURCE OUTPUT --start START --end END` queues and runs one item. `export-enqueue SOURCE PLAN.json` queues a batch or montage. `export-run JOB` runs a queued job. With no ID, run the currently queued jobs in order. |
| Monitor, cancel or resume | `export-status [JOB]`, `export-cancel JOB`, `export-run JOB --resume`. Status includes individual output states, current seconds and the validation record. An interrupted worker can leave the job marked running until it is resumed. |
| Verify and report capabilities | `media-validate OUTPUT` decodes audio and video. `media-capabilities` executes a short test for each listed encoder. `--list-only` reports advertised support. The research build and driver affect the results. |
| Configure or report storage | Put `--media-config PATH` before the command and see `media-storage`. Relative settings paths resolve from the configuration file. User-supplied media and plan paths resolve from the worker's current directory. |

## Export plans and outputs

A version 1 plan identifies its source by optional SHA-256 and selected stream index. Items carry one ordered interval each for separate clips, or multiple intervals for a montage. All items reference the same source. Select the same audio tracks and export profile throughout the job.

```json
{
  "schema_version": 1,
  "video_stream": 0,
  "profile": {"mode": "precise", "provider": "cpu", "codec": "h264", "quality": 20, "audio": "default"},
  "items": [
    {"output": "D:/VectoClip/exports/sequence.mp4", "clips": [[12.4, 17.1], [30.0, 35.2]]}
  ]
}
```

`profile` also accepts `max_edge`, `bitrate_kbps`, `audio_kbps`, `color` (`preserve` or `sdr`), `subtitles`, `fallback_precise` and `fallback_cpu`. Track selections are `none`, `default`, `all` or stream-index lists. CLI track flags accept comma-separated indexes. Precise quality values are encoder-specific and are not a common quality scale. A job can have up to 120 outputs, each with up to 32 intervals. Existing destination files trigger a collision. Use the persisted output digest when identifying a completed file.

Jobs retain `queued`, `running`, `complete`, `failed` or `canceled`. An item in `ready` has already passed validation and can be safely published after restart. Quick results include `requested_s`, `aligned_s`, `actual_s` and `alignment_adjustments_s`. Precise results include the selected source frame starts and the decoded output timing. `encoder`, `container`, `audio_tracks`, `subtitle_tracks`, `fallback` and `validation` describe the item that was actually published.

Proxy time maps back to source time as `source_first_s + (proxy_time - proxy_first_s) * scale`. Pass the original source path and decoded intervals to export. Thumbnail and proxy requests are generated on demand with no automatic proxy creation. Media and review decisions remain local.

## Storage example

```json
{
  "project": "D:/VectoClip/projects/client.sqlite3",
  "queue": "D:/VectoClip/projects/client-export.sqlite3",
  "temporary": "D:/VectoClip/scratch",
  "model_cache": "D:/VectoClip/models/hub",
  "hf_home": "D:/VectoClip/models",
  "runtime_cache": "D:/VectoClip/runtime-downloads",
  "thumbnails": "D:/VectoClip/thumbnails",
  "proxies": "D:/VectoClip/proxies",
  "benchmark_media": "D:/VectoClip/fixtures",
  "exports": "D:/VectoClip/exports",
  "ffmpeg": "D:/Tools/ffmpeg/bin/ffmpeg.exe",
  "ffprobe": "D:/Tools/ffmpeg/bin/ffprobe.exe",
  "thumbnail_limit_mib": 256,
  "proxy_limit_mib": 4096
}
```

Stop workers before relocating storage. Copy the complete model cache with its directory structure and links intact. Point the worker and any package download command at the new location, then verify the cached model opens before removing the old copy yourself. Use SQLite's backup operation or stop all writers and close the DB before copying a project. Clip plans and the export queue record absolute source and destination paths. Enqueue anew if those paths move. Benchmark scripts accept their own input or output paths.

`media-storage --clean-temporary` acquires the export worker lock and removes only the abandoned export staging and normalization files belonging to recorded jobs. It keeps validated pending output, original media, model files, completed exports and existing preview caches.
