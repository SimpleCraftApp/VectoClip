# VectoClip

SimpleCraft's Stage 0 research for a local-first Windows 11 x64 video highlight finder. The prototype ranks timestamped candidates from sampled video frames without speech recognition.

## Windows setup

Use 64-bit Python 3.12 and PowerShell from the project root. Create a separate environment for each PyTorch distribution. For HIP, replace the PyTorch install step with the compatible native Windows wheels from AMD's support matrix. The benchmark report identifies the exact HIP build used on the reference host. [AMD Windows compatibility](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html)

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip install torch==2.9.1 --no-deps --index-url https://download.pytorch.org/whl/cpu
& $python -m pip check
$env:HF_HUB_DISABLE_XET = "1"
& $python stage0.py --download-model
& $python fixture.py runs/sample.mp4
& $python stage0.py runs/sample.mp4 --prompt "a drawn character crying" --output runs/highlights.json
& $python benchmark.py runs/sample.mp4 runs/sample.annotations.json
& $python -m unittest discover -v
```

Use an explicit GPU benchmark to test an AMD installation:

```powershell
& $python stage0.py runs/sample.mp4 --backend hip --precision fp32 --repeat 2 --output runs/hip.json
```

The public model download is approximately 605 MB. The CLI verifies its cached checksum and can then run offline. Results include scene starts, relative presentation timestamps, per-prompt similarities, ranked intervals, and backend timing. Candidate relevance is the difference from the ordinary-room prompt's cosine score. A score is a ranking signal and has no probability interpretation. Ctrl+C cancels and exits with status 130. Results publish atomically after analysis.

- [Research and decisions](docs/stage-0-research.md)
- [Architecture](docs/architecture.md)
- [Model comparison](docs/model-comparison.md)
- [Hardware compatibility](docs/hardware-compatibility.md)
- [License audit](docs/license-audit.md)
- [Benchmark results](docs/benchmark-results.md)
- [Roadmap](docs/roadmap.md)

## Initial private repository

The Stage 0 snapshot is on `stage-0/research`. A draft pull request requires an initialized base branch and a distinct head. For an empty private repository, initialize `main` with a separate base commit and ensure the Stage 0 branch descends from it before pushing and opening a draft against `main`. If the Stage 0 snapshot is itself used to initialize `main`, it becomes the baseline for future branches.
