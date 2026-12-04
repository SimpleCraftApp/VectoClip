# Architecture

## Stage 2D media and export

The analysis worker keeps PyAV decoding and the existing SQLite cache. Its display derivative applies right-angle rotation and bounded HDR conversion at analysis resolution, while SDR cache identities stay stable. Export uses an independent, replaceable FFmpeg/ffprobe backend so video encoders and driver options stay separate from HIP inference. Project time zero is the selected video stream's first display frame.

The media commands probe track and color metadata, retrieve thumbnails, and encode optional proxies with a mapping back to the source clock. Exports read the original file. Quick mode copies selected compressed tracks and compares the first output image to the source keyframe. Precise mode decodes on the original clock and checks the decoded output before completing. A montage normalizes each same-source clip into an independently encoded FFV1/PCM intermediate, checks stream compatibility and then encodes the ordered sequence to the chosen profile.

The export queue uses its own SQLite DB and short durable transactions. A worker lease prevents simultaneous runners while a separate CLI invocation can request cancellation. The encoder output is staged beside its destination. The worker stores the validated digest before publishing without replacement and can reconcile a crash in the publication window. Resume preserves completed items and reruns an unfinished render from its interval start. The future shell can use the [desktop worker contract](stage-2d-desktop-contract.md).

## Stage 2C discovery and editable clips

`analyze --collect-audio` adds the existing half-second acoustic cache without changing visual scores. The separate `discover` command reads a matching completed visual report in a read-only SQLite snapshot. It retains the full supplied CLIP pool and allocates bounded timeline buckets to motion, shot transitions, quiet motion drops and optional audio. Relative baselines and small windows suppress stable loudness. Event scores record acoustic activity and visual agreement and carry no speech transcription or sound-event class guarantees.

The experimental selector accepts absolute or percentage duration, clip count, category, sensitivity and audio contribution. Optional matching Qwen output adds positive evidence to existing visual candidates. Refinement keeps the original proposal and inferred event as separate intervals, nudges legal boundaries near cues and cuts, and can join overlapping clips within the duration ceiling. The output exposes original ranks, editable intervals and automatic picks. The local HTML reviewer previews selected intervals from a user-chosen file and exports decisions as JSON without uploading the source.

## Stage 2B.1 advisory ranking

The optional adaptive plan retains the full visual pool for export and derives a bounded VLM shortlist from cached temporal and category evidence. Source duration and scene count determine the review capacity, with a caller-set maximum. Increasing that maximum preserves the previously reviewed prefix. The visual report and source digest continue to identify the cache job.

The compact response keeps observed events and changes separate from inferred significance. The model supplies one list of frame IDs. The validator derives intervals and preserves the published result schema. Raw output stays separate. Prompt revisions use distinct cache keys and compatible frame bundles remain reusable. A structurally valid reply can still contain an unsupported observation.

The bounded rank applies small positive score changes while preserving category and boundaries on visual proposals. An invalid, ordinary or insufficient result leaves the visual proposal eligible. Custom fallback requires a matching visual query. A guarded boundary variant tests local edits without shortening a clip beyond the permitted length floor. The optional diversity selector examines a bounded set of alternatives and backfills available time.

## Stage 2B contextual worker

`context-plan` reads a completed Stage 2A report and the matching visual job. The fixed pool uses CLIP ranking. The broad pool alternates visual categories with quiet, motion, cut and timeline coverage lanes. Similar context windows are deduplicated. Both pools are capped by candidate count before inference. Final selection applies unique duration, overlap suppression and a quiet-category reservation after ranking.

`context-analyze` uses one candidate at a time and loads one verified Qwen checkpoint lazily. The extractor seeks around the candidate within a bounded radius and can place additional samples in the proposed interval. Both input modes preserve display ordering and source PTS. Native video mode supplies explicit sample indexes on a microsecond clock and disables processor resampling. The runtime uses PyTorch SDPA, checks device residency and enforces a configurable HIP allocator limit. Generation checks cancellation between tokens and permits one retry for invalid reasoning.

A separate SQLite WAL cache commits validated answers and raw generation attempts by candidate. The answer key covers source identity, frame contents and times, context bounds, model and runtime, precision, modality, prompt, schema and token limit. Frame bundles have independent checksums and can be reused across prompts and models. A changed category filter or final budget reuses generic cached evidence. Corrupt answer records regenerate and damaged frame directories are quarantined. A worker that stops before a commit resumes from the last durable candidate.

CLIP ranks by visual relevance. VLM ranking uses an ordinal evidence score. The hybrid uses 30% CLIP rank and 70% VLM relevance. Refined selection also replaces the original boundaries with a clip derived from validated frame endpoints. The [reasoning schema](context-reasoning.schema.json) stores model identity, timestamped support, an evidence interval and a separate clip interval. Ground truth appears only in the evaluation and diagnostic scripts.

## Stage 2A semantic retrieval

The pinned CLIP provider remains the default. Optional SigLIP 2 shares the same device checks and normalized-vector interface, with its own fixed-size image preprocessor, 64-token lowercase prompt preprocessing, checkpoint manifest and vector dimension. Model, precision and preprocessing changes create a new embedding job. Matching CLIP analyses continue to reuse Stage 1 jobs with the same configuration and runtime. Scoring changes version the downstream query identity and leave frame and text caches reusable.

The new ranker contrasts positive ensembles with category-specific confounders, using top-two pooling. It evaluates a neighborhood within two seconds, the wider shot neighborhood within six seconds, and up to three neighboring samples on either side of a shot boundary. It records temporal novelty, sustained support, adjacent-shot support, and optional audio. Eligibility starts from visual semantics regardless of motion. The optional ambiguity sampler increases cadence near midrange motion or uncertain cut thresholds. It retains the regular cadence on static material and uses a distinct cache key. Its sample choices are independent of the encoder.

Validated vectors stream through capped past/future neighborhoods into a disk-backed SQLite candidate sort. Overlap and temporal proximity suppress repeated detections, with extra suppression for near-identical prompt responses within the same shot. Tiny overlaps between distinct events can survive. Categories can limit their share of the unique proposed clip duration. Automatic retrieval attempts to reserve up to 20% of the configured budget for eligible emotional and cinematic intervals, returning unused capacity to the shared pool. The Stage 1 comparison follows its original maximum-prompt scoring and overlap rule.

Candidate handoff version 1 keeps the exact anchor PTS, a proposed clip, the within-shot evidence interval, and a wider context interval. The source hash, provider and preprocessing identity and search provenance travel with the report. `extract` verifies source identity, seeks and exports a small timestamp-ordered JPEG sequence from one context into a new directory. Stage 2B can use this interface for candidate-only reasoning. [Handoff schema](stage2b-handoff.schema.json)

## Stage 1 engine

The executable is `python -m vectoclip`. `media` probes the chosen video stream, reads display-order frames and stores exact source PTS and rational time bases, plus normalized integer microseconds. The first usable video frame defines project zero. Audio uses that same origin, including stream offsets. VFR sampling follows timestamps and final frame duration uses frame metadata or the last timestamp delta.

The decoder retains its codec reorder state and the engine retains one thumbnail and a fixed batch of small images. A reusable scaler produces tiny luma frames for cuts and motion. A second scaler turns selected frames directly into analysis-size RGB. Mainstream compressed streams still reconstruct at encoded resolution in the decoder. Select a lower-resolution stream to reduce actual decode cost. Stage 2D adds rotation and HDR conversion for analysis images and a source-clock mapping for optional playback proxies.

`provider` lazily initializes the pinned CLIP checkpoint and declares its preprocessing/runtime identity. Visual vectors are normalized on the requested device, synchronized and stored as checksummed FP32 arrays in SQLite. Reused text vectors are keyed by exact prompt and provider. Positive and negative prompt ensembles are evaluated independently. Search uses a three-frame neighborhood and streams candidates into a disk-backed SQLite sort. A capped result list performs overlap suppression. There is no unbounded frame list or pending queue.

The visual checkpoint and its frame/scene rows commit together. Checkpoints include sample position, cut state, thumbnail and partial timing counters. After a crash, replay seeks to a preceding keyframe and verifies the saved timestamp before continuing. If the seek does not land on a usable path, replay starts at the beginning and skips already committed samples. Cancellation is checked between packets, frames, batches and ranking rows. A running device forward can finish before cancellation takes effect.

Optional audio runs as a separate streaming phase in 500 ms bins with RMS, peak, silence fraction, spectral flux and onset strength. An interrupted audio phase restarts that pass while reusing the completed visual cache. A selected audio track that cannot be decoded is reported as partial or unreadable. CLIP handles silent footage normally.

The project DB uses WAL, a crash-released writer lock and one writer per project. Cache keys include source SHA-256, media algorithm and sampling options, model hashes, runtime, preprocessing packages and precision. A logical integrity failure triggers a rebuild of the affected job on Analyze, or invalidation and a request to Analyze when reranking without the source. For physical SQLite corruption, preserve the DB and start a new project from the source or restore a backup. Scores and evidence commit to SQLite, followed by an atomic JSON export.

## Application and worker

Tauri 2, React and TypeScript fit an eventual Windows editor with a web timeline and narrow Rust commands. Use WebView2 with packaged assets and scoped file access. Keep native paths and job operations behind Rust. Electron provides a bundled, consistent browser and mature video UI libraries at the cost of a larger runtime. WinUI 3 integrates directly with Windows ML and Windows media APIs, with a Windows-specific UI stack. PySide makes Python prototyping fast but adds a different packaging and Qt licensing surface. Revisit WinUI if timeline performance or Windows media integration dominates. No shell is required in Stage 0. [Tauri architecture](https://v2.tauri.app/concept/architecture/) · [WinUI](https://learn.microsoft.com/en-us/windows/apps/winui/) · [Electron process model](https://www.electronjs.org/docs/latest/tutorial/process-model) · [Qt for Python](https://doc.qt.io/qtforpython-6/)

The future desktop shell can own worker supervision and export orchestration while the Python worker owns the Stage 1 database and engine API. Pass asset handles and timestamps, and keep raw pixels inside the worker. Consider a native integration once measured costs justify it. The app can run on one machine with no daemon or service dependency.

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

## Future state and resource control

SQLite in WAL mode stores assets, stage runs, job leases, checkpoint ranges and results. Large immutable embedding chunks live as files alongside metadata. Write and validate each chunk, atomically rename it, then register it in a short transaction. Use unique stage keys and idempotent upserts. Reclaim expired leases on restart and discard incomplete temp files. Resume from the previous committed range with overlapping context and timestamp deduplication.

Use content hash plus stream identity, preprocessing and model revision, precision, sampling configuration and stage implementation version as cache keys. Prompt/category and ranking version are downstream keys. An asset change invalidates its dependencies. Model downloads use process-safe locks, temp files, immutable revisions, expected sizes and digests. Share the optional model cache across projects and never put binaries in Git.

Bound future decode and model queues by byte budget as well as item count, cap clip contexts and keep GPU execution concurrency at one until measured otherwise. Stage 1 runs synchronously with a bounded sample batch and stores scene starts in the database.

Track queued, running, canceled, failed and complete states with work units per phase and an indeterminate state before totals are known. Check cancellation at packet, batch and checkpoint boundaries. The parent may terminate an unresponsive child after a grace period. Durable checkpoints make process death between stages recoverable. On provider errors record operator/runtime details and let policy select an explicit CPU retry. Keep partial failure distinct from completed output.

Providers declare model and modality support, format, device, precision, batch limit and timing. A remote provider is disabled until the user chooses it and approves the specific content transfer. Use the same timed evidence schema, separate local and remote cache keys, and scoped credentials in the OS credential store.
