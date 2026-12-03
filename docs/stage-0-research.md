# Stage 0 research

VectoClip needs three distinct pieces of evidence: what is in a frame, what happens over time, and which events a viewer cares about. An image-text encoder handles the first part and can seed discovery. Timed clip reasoning, audio cues and editorial ranking cover the others. Anime, gameplay and quiet emotional scenes need their own evaluation slices.

| Decision | Evidence and scope |
|---|---|
| Python research worker and PyAV | The baseline uses the existing Python inference ecosystem and streams timestamped frames through bounded batches. Evaluate native media integration after profiling and distribution review. |
| CLIP CPU baseline, SigLIP 2 challenger | Establish repeatable visual retrieval first, then compare on the same samples. Include OpenCLIP with a fixed checkpoint. |
| Qwen3-VL 2B and Qwen3.5 4B on shortlisted clips | Native video inputs support temporal reasoning. Evaluate evidence citations and audio fusion separately. Keep Qwen3-VL 4B as the within-family capacity comparison. |
| Windows ML candidate for packaged encoders | Microsoft's current Windows deployment direction. Use DirectML as a comparison, HIP for research, and CPU as an explicit fallback. |
| Tauri 2 shell, React and TypeScript after CLI gates | Rust owns persistence, job control and export. A replaceable, local worker owns model execution. |
| Start with pretrained models | Measure the misses and try prompt ensembles, sampling and reranking before considering training. |

The fixture isolates cuts, rapid movement, a quiet reaction, scenery and an ordinary negative. Its illustration style is original. It tests mechanics and provides one ranking sanity check. It cannot estimate accuracy on full-length anime, gameplay, movies, sports or podcasts. The production feasibility gate in the [roadmap](roadmap.md) requires broader annotated evidence.
