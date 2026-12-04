# Stage 4 Windows performance

The timeline renders visible ticks, intervals and thumbnail slots against source time. It caps thumbnail requests at nine timestamps, keeps at most 160 thumbnail paths in the frontend, and uses at most 192 audio buckets per request. Scrubbing updates the visual position on animation frames and limits calls to the decoder. The candidate list only mounts visible rows and a small overscan. Preview jobs share the worker gate and can be canceled when superseded.

The measured Stage 4 run used Windows 11 on Ryzen 7 9700X and Radeon RX 9070 XT, with FFmpeg 9.1 and the existing native HIP environment. A fresh profile reached the Projects screen in 1.27 s. Analysis took 9.77 s on an eight-second 720p H.264 Matroska fixture. The Windows sampler took a reading about every 200 ms. Working set totals include shared pages and can count them more than once. WDDM reports sampled dedicated resident memory. Short-lived allocations can fall between samples.

| Phase | Peak total working set (MiB) | Native shell (MiB) | WebView2 (MiB) | Python (MiB) | FFmpeg (MiB) | Peak dedicated GPU memory (MiB) | Peak temp bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Idle | 411.5 | 35.9 | 366.4 | — | — | 79.4 | 0 |
| Playback with background preview | 652.2 | 36.2 | 538.9 | 59.6 | — | 284.9 | 0 |
| Native HIP analysis | 2,691.4 | 36.5 | 510.0 | 2,127.5 | — | 957.4 | 17,020,041 |
| Scrubbing and edits | 652.4 | 36.7 | 538.8 | 60.0 | — | 226.2 | 0 |
| AMD AMF montage export | 740.1 | 36.9 | 543.0 | 49.9 | 85.3 | 247.9 | 9,532,870 |

The per-process values are from the sample at total peak. Console host memory is included in the total. Dedicated GPU and temporary storage peaks are independent maxima. This workload differs from Stage 3's shell-only sample and does not establish a before-and-after performance delta.

The same native run measured 111 animation-frame callbacks during the controlled drag with a 5.7 ms 95th-percentile gap. This measures renderer scheduling during the test gesture. It does not measure decoder seek completion or display latency.

The late seek on the 44-minute source stepped from 1,800.000 to 1,800.041 seconds and produced a 2.000-second export. 4K60 stepping advanced from 1.000 to 1.016667, and the VFR fixture advanced from 1.050 to 1.100. The worker reused the completed HIP analysis ID for a custom query, with no new video pass. [Model lock](../model-lock.json) · [Stage 2D hardware and toolchain](stage-2d-export-benchmarks.md)

Run `npm --prefix desktop test`, `npm --prefix desktop run build`, `cargo test --locked --manifest-path desktop/src-tauri/Cargo.toml` and `python -m unittest discover -v`. For the real Windows measurement, set `VECTOCLIP_VERIFY_EDITOR=1` and run `node desktop/verify-windows.mjs VIDEO FFMPEG FFPROBE PYTHON OUTPUT_DIR` with the local debug app built. The script writes captures and JSONL samples to its isolated local profile.
