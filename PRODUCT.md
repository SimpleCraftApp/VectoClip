# VectoClip

## Platform

VectoClip is a Windows 11 x64 desktop editor from SimpleCraft. Its Tauri shell connects to a local Python media and inference worker.

## Users and purpose

VectoClip helps editors turn long source videos into short, intentional cuts. An editor can find moments by category or plain language, compare suggestions against the source, trim or add clips, arrange a same-source montage, and export validated files.

## Operating context

Projects and edits persist locally. The editor keeps the source immutable, uses a preview proxy when necessary, and exports from the source. AMD HIP and CPU analysis and hardware or software encoding use the existing local environment. Audio cues and Qwen review are optional.

## Product principles

- Lead with finding the moment, then make it easy to review, trim, and export. Keep the viewer and timeline usable on compact Windows displays.
- Keep the editor in control of clip decisions. Show original, refined, and edited boundaries, and describe rank as relevance.
- Surface export validation, interruption, and resume states where editors need them.
- Keep processing local by default and preserve VectoClip and SimpleCraft attribution.

## Accessibility

Support keyboard operation, visible focus, named controls, reduced motion, light and dark themes, and display scaling. Keep selection and failure understandable without relying on color alone.
