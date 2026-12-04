# Stage 3 performance and verification

The shell keeps one worker active per app profile. The ranked view renders candidates in pages, and clip thumbnails are requested on demand. Video loads through WebView2's asset protocol, so the shell does not copy a full source into JavaScript memory.

The test commands are `npm run build`, `cargo test --locked --manifest-path desktop/src-tauri/Cargo.toml` and `python -m unittest discover -v`. Set `VECTOCLIP_TEST_FFMPEG` and `VECTOCLIP_TEST_FFPROBE` to enable the existing media integrations. Run `node desktop/verify-windows.mjs VIDEO FFMPEG FFPROBE PYTHON` from the repository root after building the debug executable to exercise the real desktop WebView using a separate local profile.

## Measured on the Windows reference PC

The debug executable occupied 15,008,768 bytes. The frontend build emitted approximately 266 kB JavaScript and 6 kB CSS before gzip. A fresh test profile reached the idle Projects screen in 1.15 seconds. One active export session showed about 34 MiB of native shell working set. That sample excludes WebView2 subprocesses and the Python worker. The CPU analysis worker peaked at 840 MiB and took 12.62 seconds on the eight-second fixture. Playback advanced successfully and the AMF output passed full worker validation.

The Python adapter separately ran native HIP on the silent fixture, reused the completed visual job for custom search, created an on-demand proxy, and published a CPU H.264 clip with 26 decoded frames. The HIP run used the same pinned CLIP checkpoint and Windows ROCm runtime as Stage 2D. [Model lock](../model-lock.json) · [Stage 2D hardware environment](stage-2d-export-benchmarks.md)

On a second desktop run the silent MPEG-4 fixture triggered the WebView playback fallback. The H.264 proxy played, the original was analyzed on the RX 9070 XT in 11.70 seconds, and four clips were exported from the original. The Projects screen became idle in 1.00 second.

An exact two-second edit across a sound onset exposed a stall in FFmpeg 9.1's default AAC coder at 192 kb/s mono. The worker now selects the alternate AAC coder for high-bitrate mono while keeping the requested bitrate and timestamp trim. The interrupted desktop batch resumed and validated all 60 frames in the unfinished item. The first completed output retained its original SHA-256. A regression test checks flash and tone alignment for this cut.

A separate run verified WebView2 seeking and playback of the earlier 4K60 HEVC and AV1 MP4 exports on the same PC. These are tested examples within the local WebView2 setup, with no cross-device playback guarantee.

The desktop adapter opened the 44-minute NASA fixture, retrieved a thumbnail at exactly 1,800.000 seconds, and validated a two-second CPU export from that point. That check exercised late seeking and export. It did not rerun full-length analysis. [Source provenance](../validation/sources.json)
