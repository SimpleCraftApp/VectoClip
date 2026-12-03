# VectoClip repository instructions

- Keep Stage 1 focused on the local engine and CLI. Use Python 3.12 on Windows x64.
- Run `python -m unittest discover -v` locally and rerun the fixture benchmark for inference changes. Run the native Windows HIP benchmark for GPU changes.
- Preserve transcript-free operation and local processing by default.
- Record exact model revisions, checksums, backend, and precision when reporting measurements. Report failed or untested device execution explicitly.
- Keep generated video, weights, dependency caches, credentials, and raw benchmark outputs out of Git. Use original or appropriately licensed fixtures, with provenance.
- Keep repository visibility private. Review dependency and checkpoint licenses before redistribution.
