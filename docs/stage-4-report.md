# Stage 4 intelligent editing workspace

The Windows app now has a zoomable source timeline, visible-range RGB thumbnail previews, a cached audio envelope, draggable trim markers and a separate montage sequence. The candidate browser supports category filters, sorting, near-duplicate filtering, batch selection and rejected highlights. Relevance remains a relative rank.

An editor block in the existing version 1 project manifest stores edited intervals, names, categories, decisions, In and Out marks, and montage order. The generated reports stay separate. Edits support split, duplicate, merge, restore and removal. Undo and redo operate within the editing session. Exports read the original source and use the existing worker's no-replace publication and output validation.

Desktop feedback saves source SHA-256, source track, model and analysis configuration, applicable original proposal, edited source timestamps and optional notes. Feedback exports are local JSON files. A newly created manual clip initially records a missed highlight. A proposal or edited clip can be marked useful or irrelevant.

On the Windows reference PC, the native Open and Save As dialogs imported `雪 素材 demo.mp4` into a new project. The adapter opened a 339-character source path, detected a missing test source after it moved, and relinked the byte-identical file. The desktop test used project and export storage on D: and source media on C:.

The real app test exercised playhead dragging, the filmstrip and waveform, editor persistence, undo and redo, frame stepping, local feedback, pointer reordering and a validated AMD AMF montage. A forced application exit during the second file of a 4K batch left the first output complete. Resuming through the desktop worker validated the unfinished file and kept the first output byte-identical. The worker also handled a 44-minute source, animation, VFR and 4K60 input with short validated CPU exports. Model weights and fixture media remain outside Git.

The silent MPEG-4 Part 2 fixture used an on-demand proxy in the actual desktop app and exported four validated CPU H.264 clips from the original. All 50 Python tests passed with FFmpeg integration enabled, along with the Rust worker contract test and four frontend editor tests.

![Actual Windows timeline with filmstrip and audio envelope](stage-4-screenshots/timeline-dark.png)

![Actual clip editor and ordered montage sequence](stage-4-screenshots/sequence-dark.png)

![Actual light-theme export workspace after montage validation](stage-4-screenshots/export-light.png)

## Manual verification checklist

- Use **New project** to open a video with spaces or Unicode in its filename. Drag a local file from Explorer onto **Drop a video here** to check the Windows drop path.
- Analyze, switch to **Ranked**, and run a custom search from the cached analysis. Change the category filter and sort order.
- Zoom the ruler, drag the playhead and trim handles, set In and Out, and add a manual clip. Split or duplicate it, then undo and redo.
- Mark a clip useful or irrelevant, add a note, and export local feedback. Reopen to check the edits and sequence.
- Reorder clips, preview the sequence, and export a montage. Cancel a longer test export and resume it from the queue. Use a disposable copy to test relinking.

[Performance measurements](stage-4-performance.md) · [Known issues](stage-4-known-issues.md)
