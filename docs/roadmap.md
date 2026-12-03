# Roadmap

## Stage 1 outcome

The CLI now streams and checkpoints visual analysis, stores reusable embeddings, supports four scoring ablations, and runs on CPU and native HIP. The longer video and interruption gates were verified on reference hardware. Lightweight temporal evidence improved precision on the small corpus, while recall stayed at 7 of 11. Audio changed the ranking without increasing recall. [Stage 1 report](stage-1-report.md) · [Accuracy details](stage-1-accuracy.md)

## Recommended Stage 2 work

1. Expand the blinded, multi-rater corpus across anime, gameplay, live action, sports, podcasts and personal footage. Include ordinary lookalikes and sustained, quiet reactions. Measure candidate recall at a fixed candidate-duration budget, false positives per minute and per-category AP before tuning.
2. Compare the pinned CLIP baseline with a pinned SigLIP 2 checkpoint on the same frames and prompts. Require a measurable recall or precision gain at an acceptable processing cost before switching. Calibrate visual negatives and prevent long encoded scenes from supplying many near-duplicate candidates.
3. Improve boundaries with separate evidence windows and final clip intervals. Preserve quiet scenes and inspect failures in where a highlight starts or ends. Test candidate-only lightweight temporal or audio classifiers independently. Consider a visual-plus-temporal default until audio improves held-out results.
4. Expand media reliability tests to rotation, HDR, multiple audio streams, damaged containers and codecs with unusual timestamp behavior. Add audio-bin resume if audio pass cost justifies it. Measure GPU memory using adapter telemetry, and qualify exact AMD redistributables before shipping. Add any new inference runtime only after a measured need.
5. Validate exact trim and keyframe-aligned export on timestamped, licensed media before building the desktop shell. Confirm A/V sync and color metadata in exported clips.

The earlier recall targets of 85% overall and 75% on quiet scenes at a 10% duration budget remain proposals for a larger evaluation. Stage 1 did not meet or formally test that budgeted gate.
