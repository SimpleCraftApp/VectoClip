# Stage 5 desktop design system

VectoClip uses a single Windows type family and an ink-violet palette. The editor pairs source time with In and Out values, a convention borrowed from spotting sheets. The source monitor, inspector and timeline use distinct panel surfaces and share the same compact controls. [Product context](../PRODUCT.md) · [Design direction](../DESIGN.md)

| Role | Dark | Light |
| --- | --- | --- |
| Workspace | `#151522` | `#F8F7FC` |
| Panels | `#1B1B2B` | `#EEEDF6` |
| App bar | `#202033` | `#E8E4F3` |
| Text | `#F2F0FA` | `#211C33` |
| Secondary text | `#B7B3CE` | `#58516C` |
| Action | `#C9BAFF` | `#5638A1` |
| Selection | `#353053` | `#E2DAF6` |
| Playhead | `#FFC886` | `#945100` |
| Validated | `#A8E0BD` | `#206140` |
| Error | `#FFB2AE` | `#A5252C` |

- **Type.** Segoe UI Variable or Segoe UI. Page titles are 28 CSS px, panel headings 16 px, controls 14 px and metadata 12 px. Use tabular numerals for time and duration.
- **Surfaces.** One-pixel separators and 5 px control corners. Use 5–10 px gaps within toolbars, 8–14 px inset space in working panels, and 24–32 px between page groups.
- **Controls.** Primary violet is reserved for the main action. Native fields, file pickers and disclosure controls keep keyboard behavior. Playback icons have text names and tooltips. Focus uses a two-pixel outline.
- **State.** Tabs expose their current or pressed state. The clip inspector labels original, refined, edited, and manual boundaries. Rejected clips have their own view. The export queue explicitly labels validation and failures.
- **Motion.** Control color changes use 160 ms. Reduced motion disables transitions. Timeline scrubbing, trim handles and panel drags update immediately.
- **Layout.** Source discovery and the inspector can be resized by dragging their dividers or using the arrow keys. Below 781 CSS px the inspector shifts below the full-width timeline. The video preserves aspect ratio and the trim region retains source timestamps.
- **Timeline density.** Selected intervals and the active clip appear by default. Editors can show the broader set with **Ranked intervals**. At fit zoom, short intervals keep a named seek button and timestamp tooltip while hiding partial on-marker labels.

Tokens and component styles live in `desktop/src/style.css`. Theme selection uses the user's setting or the OS preference. The app uses its existing product icon and draws a small set of consistent 16 px transport icons. Native system fonts and icons ship without additional asset dependencies.
