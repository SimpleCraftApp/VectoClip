# Stage 3 Windows desktop foundation

The shell provides a local project library, runtime and storage settings, a highlight workspace, and a recoverable export queue. It uses the existing VectoClip worker for analysis, ranking, clip previews and export. User edits are saved independently of generated scores.

The workspace has original and refined preview controls, optional source proxies, manual clip creation and editable start, end and category. Export accepts separate clips or an ordered same-source montage and exposes quick and precise modes. Output status follows the worker's validation and publication stages.

The Windows WebView test opened an actual H.264 Matroska fixture, ran CPU analysis, created and adjusted a manual clip, and exported the selected result through AMD AMF. The original source was on C:, and the project, cache and output were on D:.

Native HIP analysis and proxy playback were verified on a silent source, alongside cached custom search and CPU export through the original engine. The interrupted export batch recovered with its first validated file intact. All 47 Python tests passed with FFmpeg integration enabled. The Rust protocol test rejected malformed JSON and an incompatible response version.

![Actual Windows workspace in dark mode](stage-3-screenshots/workspace-dark.png)

![Actual Windows export queue in light mode](stage-3-screenshots/export-light.png)

[Desktop architecture](stage-3-desktop-architecture.md) · [Performance](stage-3-performance.md) · [Known issues](stage-3-known-issues.md)
