# Stage 5 known issues

- The compressed layout moves the inspector below the timeline under 781 logical pixels. The right pane divider is available in the side-by-side layout.
- The resolution and scaling matrix used WebView2 viewport emulation. Windows display settings and native maximize behavior still need a dedicated multi-monitor pass.
- Native Explorer drag-and-drop was attempted with a disposable local fixture. The shared desktop obscured the Explorer test window, leaving the full gesture unverified.
- Windows screen-reader coverage is still pending. Keyboard checks covered divider resizing and editing controls in the Windows app. Per-tab scroll restoration was outside the still-image finish review.
- Codec support and previews follow the existing WebView2 and proxy paths. HDR/Dolby Vision viewing, third-party redistribution, and commercial packaging keep their existing limitations. [Playback issues](stage-4-known-issues.md) · [License audit](license-audit.md)
- Analysis remains limited by the existing ranking and media evaluation results. Audio and Qwen review remain experimental. [Stage 2C evaluation](stage-2c-accuracy.md)
