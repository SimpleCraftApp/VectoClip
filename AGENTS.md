# VectoClip repository instructions

- Keep the Stage 3 desktop shell on Tauri 2, React, TypeScript and the existing Python worker contract. Pass structured requests through the native allowlist. Keep media local and keep source files immutable.
- Run the TypeScript build, native Rust tests, and Python regressions when changing worker integration. Use the installed reference hardware for claims about HIP or AMF. Keep node_modules, target, runtime binaries and test media out of Git.

- Keep Stage 2B focused on local contextual inference and evaluation. Use Python 3.12 on Windows x64.
- Run `python -m unittest discover -v` locally and rerun the fixture benchmark for inference changes. Run the native Windows HIP benchmark for GPU changes.
- Preserve transcript-free operation and local processing by default.
- Record exact model revisions, checksums, backend, and precision when reporting measurements. Report failed or untested device execution explicitly.
- Keep generated video, weights, dependency caches, credentials, and raw benchmark outputs out of Git. Use original or appropriately licensed fixtures, with provenance.
- Keep repository visibility private and GitHub Actions disabled. Review dependency and checkpoint licenses before redistribution.
- Keep source-title splits separate. Freeze annotations and scoring settings before reporting held-out results.
