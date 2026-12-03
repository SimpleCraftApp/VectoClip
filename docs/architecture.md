# Architecture

## Application and worker

Tauri 2, React and TypeScript fit an eventual Windows editor with a web timeline and narrow Rust commands. Use WebView2 with packaged assets and scoped file access. Keep native paths and job operations behind Rust. Electron provides a bundled, consistent browser and mature video UI libraries at the cost of a larger runtime. WinUI 3 integrates directly with Windows ML and Windows media APIs, with a Windows-specific UI stack. PySide makes Python prototyping fast but adds a different packaging and Qt licensing surface. Revisit WinUI if timeline performance or Windows media integration dominates. No shell is required in Stage 0. [Tauri architecture](https://v2.tauri.app/concept/architecture/) · [WinUI](https://learn.microsoft.com/en-us/windows/apps/winui/) · [Electron process model](https://www.electronjs.org/docs/latest/tutorial/process-model) · [Qt for Python](https://doc.qt.io/qtforpython-6/)

Rust owns project storage, scheduling, worker supervision, media access and export orchestration. Python owns research inference behind a small versioned request/event protocol over subprocess standard streams. Pass asset handles and timestamps, and keep raw pixels inside the worker. Consider native ORT/WinML or C++ video integration once measured startup, copies or packaging overhead justify it. The app can run on one machine with no daemon or service dependency.

## Analysis stages

1. Probe streams, rotation, edit lists, color and time bases. Keep demux/decode sequential where possible. Store integer presentation timestamps and source-to-project time mapping. Use proxies for analysis with preserved time mapping.
2. Detect hard cuts, fades and motion changes. Sample first and interior frames, preserve a minimum cadence on static shots, and increase density in short shots or around ambiguous cues. Separate cuts from optical flow and camera motion.
3. Compute reusable visual embeddings, shot-level motion summaries, audio windows and event scores. Audio uses short-time energy, spectral change and later a sound-event encoder. Missing audio has explicit missingness. Speech recognition is optional.
4. Retrieve by visual prompt ensembles, temporal novelty and audio/motion cues. Reserve independent quotas for quiet visual/affect evidence and motion/action. Retain guard bands and adjacent shots for context. Score high recall at a fixed candidate minutes budget.
5. Re-decode shortlisted intervals with context and send ordered frame/time pairs to a VLM. Combine separately timed audio evidence. Ask for bounded structured outputs citing observed frame intervals. Reject invalid timestamps and retain raw evidence and provider identity.
6. Calibrate category relevance on annotations, rank across shots, and apply diversity constraints. Automatic mode combines categories with novelty and variety. Custom requests reuse the same embeddings and run only prompt-specific retrieval and reranking.
7. Refine start/end against source timestamps, shot cuts, motion and audio onsets. Merge only compatible overlapping moments and keep distinct adjacent events. Preserve context trims and evidence intervals.
8. Persist schema-versioned highlights with source identity, start/end, category and prompt, scores, evidence, backend, precision, model revision and fallback reason. Preserve user edits separately from computed results.
9. Offer quick keyframe-aligned remux with clearly reported actual boundaries. Exact trims decode and encode with a tested high-quality profile. Preserve source aspect, timing, color metadata and audio sync, validate the written file, and atomically publish it. Probe before export and record any codec or HDR limitations.

## State and resource control

SQLite in WAL mode stores assets, stage runs, job leases, checkpoint ranges and results. Large immutable embedding chunks live as files alongside metadata. Write and validate each chunk, atomically rename it, then register it in a short transaction. Use unique stage keys and idempotent upserts. Reclaim expired leases on restart and discard incomplete temp files. Resume from the previous committed range with overlapping context and timestamp deduplication.

Use content hash plus stream identity, preprocessing and model revision, precision, sampling configuration and stage implementation version as cache keys. Prompt/category and ranking version are downstream keys. An asset change invalidates its dependencies. Model downloads use process-safe locks, temp files, immutable revisions, expected sizes and digests. Share the optional model cache across projects and never put binaries in Git.

Bound the frame queue by byte budget as well as item count, cap clip contexts and keep GPU execution concurrency at one until measured otherwise. Stream long timelines and spool scene metadata to storage. The research CLI currently retains a scene-start list in memory. It bounds frame batches and candidate evidence separately.

Track queued, running, canceled, failed and complete states with work units per phase and an indeterminate state before totals are known. Check cancellation at packet, batch and checkpoint boundaries. The parent may terminate an unresponsive child after a grace period. Durable checkpoints make process death between stages recoverable. On provider errors record operator/runtime details and let policy select an explicit CPU retry. Keep partial failure distinct from completed output.

Providers declare model and modality support, format, device, precision, batch limit and timing. A remote provider is disabled until the user chooses it and approves the specific content transfer. Use the same timed evidence schema, separate local and remote cache keys, and scoped credentials in the OS credential store.
