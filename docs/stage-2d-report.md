# Stage 2D media and export engine

VectoClip now probes local media, prepares on-demand thumbnails and proxies, and exports one clip, a separate-file batch, or an ordered montage. The worker accepts Stage 2C candidate boundaries, review decisions and manual timestamps. Export has its own persistent queue and uses a separately installed FFmpeg toolchain. Analysis continues to use PyAV and the pinned Fast CLIP provider. Audio and Qwen remain optional.

Quick export copies the selected compressed streams and verifies the first output frame against the source keyframe. It reports requested, aligned and measured output intervals. Precise export decodes, trims and re-encodes against the source presentation timeline. Before publishing, it checks decoded frame count and timing, selected audio tracks, aspect ratio, color and applicable HDR metadata. Precise export uses lossy profiles and applies supported display rotation to the picture. Fallback to precise export or CPU is opt-in and recorded.

Each output is first encoded into a staging file on the destination drive. The queue records the validated digest before publishing without replacement. A resumed batch reuses completed files and restarts an unfinished encode. Windows closes the codec process when its worker is killed. There is no partial encoder-state recovery.

The media profile accepts separate analysis projects, queue files, cache roots, preview folders, temporary workspaces, fixture locations and export destinations. Montage normalization uses one source and common intermediate stream parameters. Incompatible layouts produce an error. Fit checking reserves disk space before encoding and the proxy and thumbnail caches have independent size limits.

The draft covers the local worker only. Complete Dolby Vision playback, arbitrary HDR metadata, additional hardware drivers and a redistributable production media build remain open. [Media compatibility](stage-2d-media-compatibility.md) · [Export benchmarks](stage-2d-export-benchmarks.md) · [Desktop contract](stage-2d-desktop-contract.md) · [License audit](license-audit.md#stage-2d-media-toolchain)
