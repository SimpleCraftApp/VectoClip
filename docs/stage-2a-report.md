# Stage 2A report

Stage 2A adds contextual candidate retrieval, an optional SigLIP 2 provider, a source-title evaluation corpus, and a versioned handoff for candidate-only frame extraction. It started from the merged Stage 1 revision on private `main`. The original CLIP cache identity and Stage 1 ranking are retained.

## What changed

- New positive and negative prompt ensembles distinguish purposeful highlights from lookalikes such as an ordinary conversation, a travel view, a warm-up, or passive gameplay. Custom searches use the caller's positive and negative descriptions.
- Context retrieval pools over two- and six-second neighborhoods and considers nearby shots. It gives sustained visual evidence a way to survive, even when motion and audio are low. Candidate windows, evidence windows and the later reasoning context have separate bounds.
- Category thresholds and unique-duration caps are configurable. Automatic mode supports a quiet reservation. Distinct neighboring events can survive small overlap, while repeated near-identical responses in one shot are suppressed.
- Audio is opt-in during analysis and ranking. The CLI retains both the Stage 1 comparison and optional ambiguity-driven sampling without invalidating the existing default visual cache.

## Reliability

The Stage 2A ranker and old ranker used the same stored CLIP frame samples. The CLIP and SigLIP 2 jobs also produced identical timestamp sequences on the matched corpus. Both encoders ran in native Windows HIP FP32 and FP16, and the isolated CPU path remains available. Killing the context-retrieval worker after eight committed samples preserved them. The resumed job processed the remaining 52 and returned identical candidates. A 44-minute AV1 run produced 1,341 embeddings, and warm reranking generated zero new visual samples. [Benchmark report](stage-2a-benchmarks.md)

The annotation set spans anime, live action, gameplay, sports, video podcast, archival home footage, low-motion and ordinary scenes. The new labels are provisional and lack independent human review. At 10% held-out duration, context CLIP recovered 3/12 candidates and 3/5 quiet moments, compared with 2/12 and 1/5 for Stage 1. Context CLIP also produced 14 false positives versus 11, and regressed on the calibration title. The proposed 85% overall and 75% quiet recall targets were missed. [Accuracy report](stage-2a-accuracy.md) · [Annotation workflow](../validation/README.md)

Keep CLIP as the single default encoder. On identical held-out frame timestamps, SigLIP 2 matched only 2/12 overall and 1/5 quiet events at 10% using the same context pipeline. It showed value on a targeted hand-clasp search but required a larger download, higher peak GPU allocator memory, and longer aggregate cold wall time. SigLIP 2 remains an optional comparison. Context CLIP is the discovery default, while the Stage 1 option remains available for lower false-positive load on this evaluation.

## Stage 2B contract

[Candidate handoff version 1](stage2b-handoff.schema.json) carries source hash, original PTS and time base, candidate/evidence/context intervals, visual and temporal evidence, optional audio, retrieval relevance, and model, preprocessing and query provenance. The CLI exported eight ordered frames from a real CLIP candidate. Each export validates the source digest and allows a maximum of 24 frames from a context no wider than 12 seconds. Frame bundles keep exact timestamps and a manifest.

Stage 2B should consume those candidate windows and return scored evidence tied to observed frame timestamps. Validate that it can interpret the phase changes and relationships that the lightweight embeddings miss. Keep extraction and refinement bounded, version the reasoning cache separately, and compare against the frozen lightweight rankings at identical duration budgets. Keep model inputs local by default. [Roadmap](roadmap.md)
