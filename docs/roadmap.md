# Roadmap

## Stage 1 scope

Build the transcript-free research pipeline in the CLI. Add cacheable visual and audio tracks, test CLIP versus SigLIP 2 and OpenCLIP, add temporal VLM reranking, and verify one deployable GPU provider or formally retain CPU as the supported baseline. Test interruption and resume with persistent stage checkpoints. Start with the selected candidates and use new models only where the evaluation identifies a gap.

1. Assemble an authorized, held-out corpus covering anime, live-action, sports, gameplay, podcasts and personal video. Include dialogue-free action, restrained emotion, unremarkable footage and high-motion distractors. Record provenance and multi-rater annotation with start/end, tags and ambiguity.
2. Freeze a candidate minutes budget and compare first-pass recall, quiet-scene recall, AP@K, boundary IoU and breakdown by genre. Run VLM reranking with and without frame ordering and audio tracks. Report incorrect evidence assertions.
3. Verify Windows ML, DirectML and native HIP on the reference Radeon. Test Vulkan llama.cpp with an exact compatible model and vision projector. Keep CUDA as a separate package and compare to CPU. Measure batch sweeps, cold/warm times, adapter VRAM, RAM and precision parity.
4. Exercise rotated and variable-frame-rate clips, interrupted work, missing audio, unsupported codecs, long inputs and low disk space. Run exact export conformance on authorized samples with color, timing and audio sync checks.

Proposed exit targets for approval before corpus tuning are at least 85% candidate recall overall and 75% on quiet scenes at a 10% candidate-duration budget, improved ranking from temporal reranking, and working local resume after forced termination. Record separate latency targets after capturing reference timings on realistic media. Package dependencies only after the license review covers the actual binaries.

Desktop implementation follows the CLI feasibility gate. Stage 0 and its benchmark do not start UI development.
