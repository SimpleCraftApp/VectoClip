# Stage 2D media compatibility

The matrix describes tested combinations on Windows 11 x64 with PyAV 19.0.2 for analysis and the independently supplied FFmpeg/ffprobe 9.1 for inspection and export. A container's presence in the list does not establish support for every stream combination. `media-probe` reports stream indexes, codecs, frame-rate fields, dimensions, time bases, language tags, display rotation, aspect ratio, color and available metadata. The probe verifies the first usable decoded frame. Full analysis and export can detect damage later in a stream. [ffprobe documentation](https://ffmpeg.org/ffprobe.html)

| Input | Exercised combinations and limits |
|---|---|
| MP4 | H.264 and MPEG-4 Part 2; silent media; H.264 with English and Hindi AAC; 720p, 1440p60, 4K60 and 5120×2880. |
| Matroska | H.264 VFR; two selectable video streams; AAC and a text subtitle; HEVC Main 10 HDR10 and HLG. |
| MOV | H.264 with a 90-degree display matrix. Precise export applies the rotation and emits portrait dimensions. |
| WebM | VP8, VP9 and AV1. Playback varies by browser and configured decoder. |
| AVI | MPEG-4 Part 2 input. Precise export profiles use other containers. |
| MPEG-TS | H.264 with AAC and a nonzero origin. Complete packets from a truncated fixture remained readable. A malformed MP4 without usable headers returned an error. |
| Ogg | Theora. Two local examples decoded after handling the timed empty repeat packets described below. |

Quick export checks the requested mux against the installed build and confirms stream codecs, tracks, language, bit depth, color, rotation and aspect ratio after remuxing. MPEG-TS, AVI and WebM carry different metadata from MP4 and Matroska. A failed mux or validation stops the job unless precise fallback was explicitly enabled. Selected subtitle tracks are supported only in quick mode. Subtitle cues follow packet boundaries, and the worker does not edit them. Precise exports select one video stream and offer H.264, HEVC and AV1 where the chosen encoder and container support them. MP4 and Matroska are the common choices. The WebM precise profile uses AV1 and Opus. AVI is import and quick export only. There is no claim of certified playback in every application or device. [FFmpeg stream selection and stream copy](https://ffmpeg.org/ffmpeg.html)

## Color and timestamps

The source's first usable selected video frame defines project time zero. The probe reports the source and container origins separately. Trimming selects frames in the half-open interval beginning at the requested start and ending before the requested end. The first available VFR frame may fall after the requested boundary. Audio uses the same clock. Container edit lists, padding and B-frame packet timing can make file duration or quick boundaries differ from the request.

The model sees downscaled display images. PQ and HLG frames are converted through bounded linear-light and tone mapping code, then converted to display RGB. Right-angle rotation is applied to those images. This is an analysis approximation. The export path uses the original frames, independent color handling and a selectable preserve or HDR-to-SDR mode. HDR-to-SDR uses FFmpeg's zscale and tone mapping filters with an explicit BT.709 result. CPU HEVC preservation was verified for 10-bit PQ with static mastering coordinates, luminance, MaxCLL and MaxFALL, and for HLG. Static rationals are compared by value. Other providers must pass the same output checks. Detected Dolby Vision and dynamic HDR cannot be precisely exported. Quick export has only bounded metadata inspection for these formats. [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html)

## Theora and damaged sources

The earlier *Big Buck Bunny* Theora sample began with a real 240×134 frame followed by empty packets carrying valid timestamps. PyAV's packet decode reported an invalid argument if those repeat packets were sent to the codec. The worker now skips timed empty Theora packets, keeps the next real frame's original timestamp and still flushes on the untimed end-of-stream packet. Full local decode yielded 14,191 distinct timestamped frames for that source and 1,489 for the earlier *0 A.D.* fixture, with no terminal errors. Existing usable caches remain eligible. Re-analysis rebuilds an older Theora result known to end on that error.

A valid initial frame does not prove the remaining file is intact. Analysis can report partial results. The precise worker stops on decoding errors, and publication requires a valid decoded output. Some sources with missing indexes, nonmonotonic clocks, unusual display matrices, unknown metadata or incompatible selected tracks will still require a different profile or source repair.
