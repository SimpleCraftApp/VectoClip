# Stage 3 known issues

- Highlight accuracy remains limited. Stage 2C found two of six events on the new sources at a 10% duration budget and missed both quiet events. Editable and manual clips remain available. [Stage 2C accuracy](stage-2c-accuracy.md)
- WebView2 on the reference PC sought and played the tested H.264 Matroska, HEVC MP4 and AV1 MP4 files. The silent MPEG-4 Part 2 fixture required a proxy. HDR presentation and Dolby Vision playback remain unverified.
- AMD HIP and AMF depend on their independently installed runtime and driver. Hardware advertised by the FFmpeg build may fail when tested on this PC. NVIDIA and Intel remain unverified here.
- This is an internal build rooted in a source checkout. The launcher does not package or install Python, FFmpeg, codecs, AMD libraries, or model weights. Public distribution requires a separate licensing and packaging review. [License audit](license-audit.md)
- The timeline uses one source and one editable interval at a time. Same-source assembly is supported. There is no multitrack editor or transition authoring.
- The desktop verification ran the actual WebView, analysis, edits, preview and export. Native file-picker interaction and drag-and-drop were not automated. The experimental Qwen desktop option was not measured in the final run.
