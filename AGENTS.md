# VectoClip repository instructions

- Keep Stage 2B focused on local contextual inference and evaluation. Use Python 3.12 on Windows x64.
- Run `python -m unittest discover -v` locally and rerun the fixture benchmark for inference changes. Run the native Windows HIP benchmark for GPU changes.
- Preserve transcript-free operation and local processing by default.
- Record exact model revisions, checksums, backend, and precision when reporting measurements. Report failed or untested device execution explicitly.
- Keep generated video, weights, dependency caches, credentials, and raw benchmark outputs out of Git. Use original or appropriately licensed fixtures, with provenance.
- Keep repository visibility private and GitHub Actions disabled. Review dependency and checkpoint licenses before redistribution.
- Keep source-title splits separate. Freeze annotations and scoring settings before reporting held-out results.
