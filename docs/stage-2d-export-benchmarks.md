# Stage 2D Windows export benchmarks

Windows 11 x64, Ryzen 7 9700X, Radeon RX 9070 XT 16 GB, driver `32.0.32015.16001`. Export uses Gyan's FFmpeg 9.1 full build at FFmpeg revision `74e4393595`, with archive SHA-256 `1a86f2c8b51b4990ae9a0b0f8bd4f345f5c79389d293ac3fda128a58ec507b16`. CPU and AMD AMF both encoded a 12-second excerpt from the same synthetic 3840×2160, 60 fps, 8-bit SDR H.264 source. All six MP4 outputs decoded to 720 frames and 12.000 seconds. The source was silent. Each profile targeted 20 Mb/s, and achieved file sizes differed. [Pinned release](https://github.com/GyanD/codexffmpeg/releases/tag/9.1)

| Encoder | Encode s | Frames/s | Encode and validation s | Peak encoder RAM MiB | Sampled dedicated VRAM MiB | File MiB | PSNR dB |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPU H.264 | 9.04 | 79.6 | 25.06 | 2,909 | — | 28.55 | 38.56 |
| CPU HEVC | 25.16 | 28.6 | 38.25 | 1,512 | — | 28.71 | 38.51 |
| CPU AV1 | 11.40 | 63.2 | 22.79 | 2,996 | — | 30.52 | 38.13 |
| AMD AMF H.264 | 5.82 | 123.8 | 18.62 | 290 | 102.6 | 28.92 | 38.55 |
| AMD AMF HEVC | 6.57 | 109.6 | 21.97 | 291 | 102.6 | 28.70 | 39.16 |
| AMD AMF AV1 | 7.94 | 90.7 | 25.32 | 291 | 102.6 | 30.74 | 38.45 |

Encode time measures the external process, including source decode and mux. The second timing includes the source-frame scan, probe and full output validation. Peak RAM is the FFmpeg process's Windows peak working set. Dedicated GPU memory is sampled per encoder process through Windows performance counters every 50 ms. A dash indicates that the counter had no matching GPU process instance for the software run. PSNR compares decoded, aligned images against the same decoded source excerpt. This is one synthetic run at each setting. It neither measures perceptual quality on natural footage nor establishes a codec ranking at equal bitrate.

The 720×480 capability probe completed H.264, HEVC and AV1 on CPU and AMD. The first AMD HEVC check at 320×240 failed initialization with AMF error 5. A 1080p test and the larger export both succeeded. NVENC failed because `nvcuda.dll` was absent. Intel QSV failed to create an MFX session. There is no verified NVIDIA or Intel execution on this system. [AMD FFmpeg instructions](https://github.com/GPUOpen-LibrariesAndSDKs/AMF/wiki/FFmpeg-and-AMF-HW-Acceleration)

## Reliability and synchronization

The Windows cancellation and forced-stop run queued a half-second clip and an 11-second clip from a 4K source. Both interrupted after the first file completed. Cancellation exited 130. A forced stop left 1,572,912 bytes of unpublished output. Restart left the original source and first output unchanged and delivered a decoded 660-frame, 11-second second clip in both cases. A separate automated test interrupted after validation and resumed from the ready-to-publish state. Another exercised a selected-order montage with two audio tracks. A synthetic flash and tone aligned within one 30 fps frame after precise export.

The integration suite checks VFR frame selection, rotated output, a nonzero transport-stream timestamp, two audio languages, silent sources, failed input, proxy reuse and 10-bit HDR10/HLG preservation. The Matroska quick-export test compares all decoded output frame hashes against the corresponding original frames. Each quick job checks its first decoded image and reports actual frame coverage separately from its requested range. Full synthetic decode also completed for 1440p60 (240 frames), 4K60 (840 frames) and 5120×2880 (24 frames).

A long CPU export on the existing 44-minute NASA validation source trimmed 80–200 seconds to H.264/AAC at a 480-pixel edge. The decoded result held 2,880 frames and one audio track across 120.000 seconds. The CLI completed in 4.26 seconds and wrote 21,274,870 bytes. [Source provenance](../validation/sources.json)

The complete CLI workflow also ran with *Gran Dillama* on `C:` and export queue, preview cache, scratch and output on `D:`. CPU Fast processed 86 visual samples. Discovery proposed three clips within an 18-second budget. A manual edit requested 87.585–93.528 seconds. The thumbnail and proxy both identified the first source frame at 87.625 seconds. The final output decoded 142 frames across 5.917 seconds. [Source provenance](../validation/stage2c.json)

## Native analysis regression

CLIP FP16 ran with PyTorch `2.15.0+rocm10.2.0` and native HIP `7.17.26434`. The checkpoint revision was `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, with weight SHA-256 `a63082132ba4f97a80bea76823f544493bffa8082296d62d71581a4feff1576f`. The original 12-second silent fixture processed 13 samples in 11.61 seconds wall time, with 2.06 GiB peak RAM and 0.375 GiB allocated on HIP. Its warm worker took 0.26 seconds. The earlier *Gran Dillama* Stage 2C job reused its visual and audio checkpoints with zero new samples. The new PQ fixture ran two tone-mapped samples through native HIP in 10.64 seconds of engine time. AMD's optional MIOpen tuning database emitted a warning, and inference completed. [Model lock](../model-lock.json)

## Reproduce

```powershell
$env:VECTOCLIP_TEST_FFMPEG = "D:/Tools/ffmpeg/bin/ffmpeg.exe"
$env:VECTOCLIP_TEST_FFPROBE = "D:/Tools/ffmpeg/bin/ffprobe.exe"
python -m unittest discover -v
python stage2d_fixtures.py runs/stage2d-fixtures --ffmpeg $env:VECTOCLIP_TEST_FFMPEG --ffprobe $env:VECTOCLIP_TEST_FFPROBE
python stage2d_benchmark.py runs/stage2d-fixtures/4k60.mp4 --ffmpeg $env:VECTOCLIP_TEST_FFMPEG --ffprobe $env:VECTOCLIP_TEST_FFPROBE
python stage2d_recovery.py runs/stage2d-fixtures/4k60.mp4 --ffmpeg $env:VECTOCLIP_TEST_FFMPEG --ffprobe $env:VECTOCLIP_TEST_FFPROBE
```

The scripts create local synthetic media and keep raw reports outside Git. Supply separate input and output paths to place the large files on another drive.
