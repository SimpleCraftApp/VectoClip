# Stage 4 known issues

- Stage 2C detected two of six fresh events at its 10% duration budget and missed both quiet events. Stage 4 preserves the detector and adds editorial controls and feedback. It does not provide new accuracy measurements. [Stage 2C accuracy](stage-2c-accuracy.md)
- Native Windows file selection and saving were verified. A separate Explorer-to-app drop was interrupted by input on the shared desktop and remains unverified. Pointer reordering inside the montage sequence passed in the actual app.
- This stage exercised late seeking and short export on the 44-minute source. Full analysis of that video and interactive testing on a multi-hour asset were outside the measured runs.
- Frame stepping uses source presentation timestamps and requires seekable, decodable frames. The playback audio track control appears when the local WebView implements it. Proxy coverage is limited to the requested range. WebView HDR, Dolby Vision, and decoder support outside the reference setup remain unverified.
- Undo and redo history stays in the editing session. The last saved edits, timeline marks and sequence order survive reopening.
- The development launcher uses the source checkout and an external media toolchain. Redistribution and codec licensing remain open. [License audit](license-audit.md)
