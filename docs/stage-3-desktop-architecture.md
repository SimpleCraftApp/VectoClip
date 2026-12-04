# Stage 3 desktop architecture

One Tauri window hosts a React and TypeScript client. Rust accepts a fixed map of typed JSON operations, starts an explicitly selected Python executable with separate arguments, and relays structured progress before returning a validated version 1 result. The worker delegates analysis, discovery, preview and export to the existing CLI functions. There is no network service.

The shell reads worker stdout separately from progress and diagnostics on stderr. One task per application profile owns the Python worker lock. Cancellation uses a per-process flag polled by the worker's existing cancellation check, including during FFmpeg work. A Windows kill-on-close Job Object covers the Python process tree during shutdown. Windows invokes the worker with a separate process group. SQLite checkpoints and the export queue retain their existing recovery contract.

The manifest stores source identity, original path, metadata, settings and user edits. Derived ranking and the SQLite databases live beside it. Relinking requires the same source digest. Removing a recent entry updates the recent list and leaves the project and source on disk. Export uses the original source and existing final validation.

The WebView asset protocol starts with an empty scope. Rust grants access to individual source and preview files returned by the worker. The video element streams source bytes via WebView2. Optional proxies retain the source-to-proxy mapping from the media worker. [Stage 2D worker contract](stage-2d-desktop-contract.md) · [Tauri asset scope](https://v2.tauri.app/security/asset-protocol/)
