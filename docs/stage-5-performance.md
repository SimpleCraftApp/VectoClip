# Stage 5 Windows performance

The reference setup was Windows 11 x64, Ryzen 7 9700X, Radeon RX 9070 XT, native AMD HIP, and FFmpeg 9.1. The comparable gesture and export run used the same eight-second 720p H.264 test fixture as Stage 4, with audio cues, manual edits and an H.264 AMF montage. Model and toolchain versions follow the existing Windows validation. [Stage 4 baseline](stage-4-performance.md) · [Model lock](../model-lock.json)

| Metric | Published Stage 4 | Stage 5 |
| --- | ---: | ---: |
| Launch to Projects | 1.27 s | 1.14 s |
| Idle working set peak | 411.5 MiB | 419.3 MiB |
| Playback and preview working set peak | 652.2 MiB | 623.0 MiB |
| HIP analysis working set peak | 2,691.4 MiB | 2,676.6 MiB |
| Scrub and edit working set peak | 652.4 MiB | 648.7 MiB |
| AMD AMF export working set peak | 740.1 MiB | 737.6 MiB |
| Controlled scrubbing renderer gap, p95 | 5.7 ms | 5.7 ms |

A fresh Stage 4 capture on the same day sampled 413.2 MiB at idle and a 5.7 ms p95 renderer gap. Earlier Stage 5 launches varied from 0.61 to 1.48 seconds. Analysis took 11.22 s in the final Stage 5 run. The renderer scheduled 116 animation frames during the controlled drag. Its p95 gap measures scheduling during the gesture. Decoder seek latency and motion-to-photon latency were outside this measurement.

The sampler aggregates Windows working sets every 200 ms. Shared pages can count multiple times, and short-lived allocations can occur between samples. The final run used 7.8 MiB more at idle than the published Stage 4 run. The export staging peak was 9,532,870 bytes. The local debug executable is 15,021,568 bytes and the frontend build is 310,645 bytes.

The redesign retains a virtualized candidate list and bounded timeline previews. Candidate and montage derivations are memoized against project data, so playhead updates can reuse them.

For a local run, set `VECTOCLIP_VERIFY_EDITOR=1`, `VECTOCLIP_VERIFY_DESIGN=1`, and `VECTOCLIP_VERIFY_PROVIDER=amf`, then run `node desktop/verify-windows.mjs VIDEO FFMPEG FFPROBE PYTHON OUTPUT_DIR` with the debug build present. The isolated profile records screenshots, a result JSON, and process samples.
