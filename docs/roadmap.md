# Roadmap

## Stage 1 outcome

The CLI now streams and checkpoints visual analysis, stores reusable embeddings, supports four scoring ablations, and runs on CPU and native HIP. The longer video and interruption gates were verified on reference hardware. Lightweight temporal evidence improved precision on the small corpus, while recall stayed at 7 of 11. Audio changed the ranking without increasing recall. [Stage 1 report](stage-1-report.md) · [Accuracy details](stage-1-accuracy.md)

## Recommended Stage 2 work

Stage 2A compared CLIP and SigLIP 2 on matching timestamps, added the time-budget protocol and evaluated new held-out titles. CLIP remains the default encoder. The context ranker is available alongside the Stage 1 comparison, with audio off by default. [Stage 2A report](stage-2a-report.md) · [Evaluation](stage-2a-accuracy.md)

1. Obtain independent annotations and expand the held-out set, especially multi-shot reactions, sports and gameplay. Assess inter-rater agreement and use a new calibration split before changing prompts or category thresholds.
2. Use [handoff version 1](stage2b-handoff.schema.json) to reason over ordered candidate contexts. Compare lightweight ranking, contextual reranking, and timestamp refinement on the same source windows at identical duration budgets. Keep negative-only titles in the report.
3. Examine short actions hidden within routines, silent reactions that depend on preceding shots, and long holds that CLIP retrieves only in fragments. Require Stage 2B to cite the relevant observations and separate evidence timestamps from proposed export boundaries.
4. Keep multiple visual models optional until an accuracy gain warrants their cost. Check audio contribution independently from context and keep the visual path usable on silent media.
5. Validate trim and export, rotation, color metadata, HDR and audio sync before building the desktop shell. Measure adapter-level memory and qualify AMD redistribution terms separately.

The development targets remain 85% overall and 75% quiet/emotional recall at a 10% duration budget. Treat reviewed-window performance as a small-corpus diagnosis.
