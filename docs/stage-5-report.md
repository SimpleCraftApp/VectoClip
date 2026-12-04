# Stage 5 Windows desktop redesign

The Windows application leads with finding moments, then provides a source monitor and timeline for review and trimming. When screen space is tight, that workflow takes priority. The workspace uses a spotting sheet's paired boundary values and source clock as the basis for the visual system. [Design system](stage-5-design-system.md)

## What changed

- **Projects.** Import or open a project from the top-level library. Recent entries show source names, durations and missing-source status with an available thumbnail.
- **Discovery.** The custom prompt and cached-search action are visible near the category selector. Advanced inference controls sit in an expandable group.
- **Editor.** The docked source timeline spans the workspace. The source monitor has compact transport controls, and independent Highlights, Clip, and Montage views share the resizable inspector.
- **Exports.** The export form keeps the clip count and duration visible above output options. The queue distinguishes validated outputs and retains native recovery actions.
- **Settings.** General, Appearance, AI and performance, Playback, Export, Storage, Diagnostics and About use a consistent navigation pattern.

The existing Python analysis, Rust bridge, and SQLite editing and export paths are reused. The recent-project response adds display metadata.

## Design review

The Stage 4 capture showed discovery settings competing with the monitor and pushed parts of the timeline below the visible editing surface. The redesign gives the monitor and timeline separate space and puts rarely used controls behind disclosures. The independent finish review marked all four corrections resolved in the Windows captures. They covered inspector header overlap, inconsistent montage control alignment, validation detached from its fields, and an idle prompt during active analysis.

## Windows verification

- Captured the live Stage 4 desktop before editing and the rebuilt Stage 5 Windows app after the layout correction.
- Verified that `Launch VectoClip.vbs` opens the rebuilt executable.
- Passed 50 Python tests, four TypeScript editor tests, the Rust worker-contract test, and the production frontend build.
- Ran the Windows import-to-export workflow with AMD HIP and AMD AMF. The harness creates the project through the real native bridge, opens it from Projects, then exercises the editor and export UI. It verified playback, an edited clip, thumbnail, waveform, undo and redo, frame stepping, montage reordering, and a validated output.
- Ran the silent MPEG-4 fixture through the playback proxy, CPU inference, and validated libx264 export. Four clips were saved.
- Native HIP analysis generated 55 ranked candidates on the existing `Gran Dillama` film fixture. Typing a prompt activated custom search, and reranking reused the completed analysis ID.
- Interrupted a CPU AV1 export during its second item. Recovery preserved the first validated output's digest and completed the second item.
- Tested the WebView2 editor at 1280×720, 1920×1080, and 2560×1440 with the recorded 100%, 125%, and 150% scale combinations. The tested shell and side panes fit without horizontal overflow. Keyboard divider resizing passed.
- Checked text contrast against the actual dark and light tokens. The sampled foreground pairs for body text, secondary text, primary actions, and errors measured 6.23:1 or higher.

## Screenshots

| Workflow | Stage 4 before | Stage 5 after |
| --- | --- | --- |
| Projects | [Before](stage-5-screenshots/before/projects-dark.png) | [Dark](stage-5-screenshots/after/projects-dark.png) · [Light](stage-5-screenshots/after/projects-light.png) |
| Discovery | [Before](stage-5-screenshots/before/discovery-dark.png) | [Dark](stage-5-screenshots/after/discovery-dark.png) · [Light](stage-5-screenshots/after/discovery-light.png) |
| Active analysis | [Before](stage-5-screenshots/before/analysis-dark.png) | [Dark](stage-5-screenshots/after/analysis-dark.png) · [Light](stage-5-screenshots/after/analysis-light.png) |
| Editing and timeline | [Before](stage-5-screenshots/before/timeline-dark.png) | [Dark](stage-5-screenshots/after/workspace-dark.png) · [Light](stage-5-screenshots/after/workspace-light.png) |
| Montage | [Before](stage-5-screenshots/before/sequence-dark.png) | [Dark](stage-5-screenshots/after/sequence-dark.png) · [Light](stage-5-screenshots/after/sequence-light.png) |
| Export | [Before](stage-5-screenshots/before/export-light.png) | [Dark](stage-5-screenshots/after/export-dark.png) · [Light](stage-5-screenshots/after/export-light.png) |
| Settings | [Before](stage-5-screenshots/before/settings-dark.png) | [Dark](stage-5-screenshots/after/settings-dark.png) · [Light](stage-5-screenshots/after/settings-light.png) |
| Empty and error states | | [Empty projects](stage-5-screenshots/after/projects-empty-dark.png) · [Invalid boundaries](stage-5-screenshots/after/trim-error-dark.png) |

The film fixture shows how the timeline reads with real highlights. [Ranked highlights](stage-5-screenshots/after/ranked-dark.png) · [Cached prompt search](stage-5-screenshots/after/cached-search-dark.png) · [Frame attribution](stage-5-screenshots/after/LICENSING.md)

Build locally and open `Launch VectoClip.vbs` from the repository root. This is an internal Windows development build. [Build instructions](../README.md) · [Performance](stage-5-performance.md) · [Known issues](stage-5-known-issues.md)
