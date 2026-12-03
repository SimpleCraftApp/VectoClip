# VectoClip

SimpleCraft's local-first Windows 11 x64 video highlight engine. The CLI retrieves timestamped candidates using visual semantics, neighboring-frame evidence, motion and optional audio. Analysis and ranking work without speech recognition.

## Windows setup

Use 64-bit Python 3.12 and PowerShell from the project root. The CPU setup uses the standalone PyTorch CPU wheel. The model download is shared by default across Python environments via the Hugging Face cache.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip install torch==2.9.1 --no-deps --index-url https://download.pytorch.org/whl/cpu
& $python -m pip check
$env:HF_HUB_DISABLE_XET = "1"
& $python -m vectoclip download-model
& $python fixture.py runs/sample.mp4
& $python -m vectoclip --project runs/sample-project.sqlite3 analyze runs/sample.mp4 --output runs/highlights.json
& $python -m unittest discover -v
```

For the RX 9070 XT, install a compatible native Windows AMD driver and use a separate environment. The reference driver was `32.0.32015.16001` and the wheel target is `gfx1201`. Other AMD devices require their matching architecture and supported driver. [AMD ROCm 10.2 installation](https://rocm.docs.amd.com/en/docs-10.2.0/install/rocm.html)

```powershell
py -3.12 -m venv .venv-hip
$hip = ".\.venv-hip\Scripts\python.exe"
& $hip -m pip install -r requirements.txt
& $hip -m pip install -r requirements-hip.txt --index-url https://stable.repo.amd.com/rocm/whl-next/
& $hip -m pip check
& $hip -m vectoclip --project runs/hip-project.sqlite3 analyze runs/sample.mp4 --backend hip --precision fp16 --output runs/hip.json
```

Model weights take about 605 MB. The CPU environment measured about 844 MiB installed. The AMD runtime, device libraries, PyTorch, and torchvision require several GiB; allow about 8 GiB free for installation and caches. Model download verifies each file against [model-lock.json](model-lock.json) and can refresh a damaged file. Analysis runs offline after installation.

## Resume, search and compare

Progress events go to standard error as JSON. Ctrl+C cancels and exits with status 130. Repeat the same `analyze` command on the same project to resume. `status` lists job IDs. `rank` opens the completed embedding cache directly, so the original video can be offline. Keep the same provider environment when reranking a cached job.

```powershell
& $python -m vectoclip --project runs/sample-project.sqlite3 status
$job = ((& $python -m vectoclip --project runs/sample-project.sqlite3 status) | ConvertFrom-Json)[0].id
& $python -m vectoclip --project runs/sample-project.sqlite3 rank $job --category custom --prompt "a drawn character crying" --negative "an empty room" --output runs/search.json
& $python stage1_benchmark.py runs/sample.mp4 --device cpu --profile balanced --ablations
```

The rank command accepts a full job ID or a unique hexadecimal prefix. Categories are `aura`, `action`, `emotional`, `cinematic`, and `auto`. Repeat `--prompt` or `--negative` for ensembles. Select `--quality fast|balanced|high` and override batch, cadence, analysis edge or stream index as needed. Audio is experimental. Select `--mode full` at analysis time to compute audio and use it in ranking, or `--mode audio` to isolate its contribution. The default ranking signal is visual plus temporal. Scores are weighted cosine margins without a probability interpretation.

Use `--retrieval stage1 --mode temporal` for the Stage 1 comparison. Use `--retrieval context` for contextual evidence and the Stage 2B handoff. With context retrieval, `--budget-percent 10` caps unique proposed duration at 10% of the source and `--quiet-share 0.20` requests a quiet-category reservation in automatic mode. `--sampling-policy ambiguity` is an optional analysis setting, independent of model choice.

A `--weights` JSON file can override prompts, thresholds and feature weights by category:

```json
{
  "emotional": {
    "positive": ["a quiet reaction after a loss", "a tearful goodbye"],
    "negative": ["a neutral conversation in a room"],
    "temporal": 0.28,
    "motion": 0.0,
    "audio": 0.02,
    "threshold": 0.025,
    "budget_share": 0.5
  }
}
```

For the Stage 0 baseline, run `stage0.py` or `benchmark.py` using the same verified model files.

## Optional model comparison and candidate handoff

Download SigLIP 2 explicitly if you want to compare models. It uses the same dependencies and a separate ~1.54 GB pinned snapshot. CLIP remains the default.

```powershell
& $hip -m vectoclip download-model --model siglip2
& $hip stage2a_eval.py run --split heldout --warm --custom
```

To export ordered frames, select a candidate from a context retrieval report. The destination must be a new directory. The extractor checks source identity and bounds output by the candidate context, frame count and image edge.

```powershell
$report = Get-Content runs/highlights.json -Raw | ConvertFrom-Json
& $python -m vectoclip extract runs/highlights.json $report.candidates[0].id runs/sample.mp4 runs/candidate-context --max-frames 12
```

- [Stage 2A report](docs/stage-2a-report.md)
- [Stage 2A accuracy](docs/stage-2a-accuracy.md)
- [Stage 2A benchmarks](docs/stage-2a-benchmarks.md)
- [Corpus acquisition and annotation](validation/README.md)
- [Stage 2B candidate schema](docs/stage2b-handoff.schema.json)
- [Stage 1 implementation and limits](docs/stage-1-report.md)
- [Stage 1 performance](docs/stage-1-benchmarks.md)
- [Accuracy and corpus provenance](docs/stage-1-accuracy.md)
- [Research and decisions](docs/stage-0-research.md)
- [Architecture](docs/architecture.md)
- [Model comparison](docs/model-comparison.md)
- [Hardware compatibility](docs/hardware-compatibility.md)
- [License audit](docs/license-audit.md)
- [Benchmark results](docs/benchmark-results.md)
- [Roadmap](docs/roadmap.md)

## Private repository baseline

The `stage-0-complete` tag records the verified original Stage 0 commit. The initial private `main` was created from that same commit. Stage 1 verification runs locally.
