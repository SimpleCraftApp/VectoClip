# VectoClip

## Windows desktop development build

Install the Windows Tauri prerequisites, then build the shell from this checkout. The shell uses an existing Python 3.12 VectoClip environment and separately installed FFmpeg and FFprobe. It does not install models or media runtimes.

```powershell
Set-Location desktop
npm ci
npm run build
cargo build --locked --manifest-path src-tauri/Cargo.toml
```

Double-click `Launch VectoClip.vbs` in the repository root after building. In **Settings → AI and performance**, select the inference environment, FFmpeg, and FFprobe. Save, then check the runtime under **Diagnostics**. The development executable expects this checkout to stay at the build path. Choose independent working folders under **Storage**.

[Tauri Windows prerequisites](https://v2.tauri.app/start/prerequisites/) · [Stage 3 report](docs/stage-3-report.md) · [Desktop architecture](docs/stage-3-desktop-architecture.md) · [Known issues](docs/stage-3-known-issues.md)

## Editing workspace

Zoom and scrub the source timeline, then edit a candidate or add a missing highlight manually. `I` and `O` set In and Out, `S` splits the active clip, the arrow keys step by source frames, and `[` and `]` move between clips. `Ctrl+Z` and `Ctrl+Shift+Z` undo and redo changes. Arrange selected clips in the montage sequence or export them as separate files.

The launcher follows `CARGO_TARGET_DIR` if it is set in the Windows environment. A different drive can hold build outputs, model caches, preview media and exports. [Stage 4 report and checklist](docs/stage-4-report.md) · [Performance](docs/stage-4-performance.md) · [Known issues](docs/stage-4-known-issues.md)

In the workspace, choose a discovery category or describe a moment in your own words. Use **Highlights** to browse results, **Clip** to compare and adjust boundaries, and **Montage** to order selected clips. Drag the dividers or focus one and use the arrow keys to resize a panel. [Stage 5 desktop redesign](docs/stage-5-report.md)

SimpleCraft's local-first Windows 11 x64 video highlight engine. The CLI retrieves timestamped candidates with CLIP and can optionally use Qwen3-VL to review short, ordered frame sequences. Analysis and ranking work without speech recognition.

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

## Audio-assisted discovery and local review

Fast CLIP remains the default. Collect audio separately from visual ranking when you want to test audio-assisted discovery. `discover` uses the saved report and SQLite project without loading Qwen or re-encoding the video.

```powershell
& $hip -m vectoclip --project runs/editorial.sqlite3 analyze runs/corpus/gran-dillama.webm --backend hip --precision fp16 --mode temporal --top 500 --collect-audio --output runs/editorial-visual.json
& $python -m vectoclip --project runs/editorial.sqlite3 discover runs/editorial-visual.json --mode multimodal --audio-weight 0.5 --budget-seconds 20 --max-clips 6 --min-duration 2 --max-duration 10 --output runs/editorial.json
& $python -m vectoclip review runs/editorial.json runs/corpus/gran-dillama.webm --output runs/editorial-review.html
```

- Use `--mode temporal` for visual, motion and scene evidence, or `--mode audio-score` to test audio scores without adding audio-only candidates. Audio score zero and unavailable audio leave the visual path usable. `--mode uniform` and `--mode scene` offer nonsemantic baselines.
- Set an absolute cap with `--budget-seconds`, a percentage with `--budget-percent`, or supply neither to use the clip-count limit. `--sensitivity` adjusts independent proposal thresholds. The report stores the original ranked list, editable proposals and automatic picks separately.
- Use `--before`, `--after`, `--no-scene-alignment`, `--no-onset-alignment`, `--no-continuation` and `--consolidate` to control refinement. `--no-refine` uses the original intervals. For a custom query, build the visual report with `--category custom --prompt`, then use `discover --category custom`.
- Open the generated HTML file in a browser and choose the local source. Review automatic picks, browse editable or original candidates, mark missed events, and export decisions as JSON. The report operates locally. `--context-report` optionally adds advisory evidence from a matching automatic contextual run.
- `--project`, output paths and benchmark `--media` or `--output-dir` accept absolute paths, including other drives. Set `HF_HOME` for the Hugging Face cache and `TEMP` and `TMP` for temporary work. Existing model caches can be reused directly. Review exports, media and databases remain outside Git.

[Stage 2C report](docs/stage-2c-report.md) · [Accuracy and audio ablations](docs/stage-2c-accuracy.md) · [Windows benchmarks](docs/stage-2c-benchmarks.md)

## Local contextual analysis

Use the HIP environment above for the measured reference configuration. Download the 4.26 GB Qwen3-VL 2B checkpoint once. The download checks SHA-256 for the weights and processor files. Contextual inference runs offline with an explicit backend and precision.

```powershell
& $hip -m vectoclip download-context-model --model 2b
& $hip -m vectoclip --project runs/hip-project.sqlite3 analyze runs/sample.mp4 --backend hip --precision fp16 --retrieval context --mode temporal --top 500 --output runs/visual.json
& $hip -m vectoclip --project runs/hip-project.sqlite3 context-plan runs/visual.json --output runs/context-plan.json
& $hip -m vectoclip context-analyze runs/context-plan.json runs/sample.mp4 --backend hip --precision bf16 --cache runs/context.sqlite3 --budget-percent 10 --output runs/context.json
```

- **Fast** uses `analyze --quality fast`. **Balanced** reviews up to eight six-frame contexts. Use `--profile deep` on both contextual commands for up to twenty ten-frame contexts with denser sampling near each candidate. The adaptive planner can use fewer contexts for short sources.
- Keep the visual report unbudgeted and use `--max-candidates` for the amount of VLM work. `--budget-percent` controls the final unique clip duration. The adaptive plan keeps the full CLIP pool eligible for the experimental `bounded` rank. `--pool broad` and `--pool fixed` reproduce the earlier review strategies. `--selector diverse` tests a budget-aware alternative to the greedy selector.
- Use `--category emotional` to filter compatible cached evidence. For custom retrieval, create a visual report with `--category custom --prompt "a silhouette steps into the light"`, then analyze its plan with the same `--custom` text. That keeps custom CLIP candidates eligible if Qwen fails. `--raw-output` exports generation attempts separately from validated results.
- Repeat the command with the same `--cache` to resume after interruption. `--gpu-mib` defaults to 12,288 MiB. CPU contextual inference requires compatible torchvision in the CPU environment (`torchvision==0.24.1` for the CPU wheel above) and an explicit `--backend cpu --precision fp32`. The fast CPU path uses its existing dependencies.
- The optional 4B checkpoint needs a separate 8.88 GB download. Use `download-context-model --model 4b` and choose `--model 4b` when analyzing the plan.

To try the diversity selector on the full CLIP pool without loading Qwen, run `python -m vectoclip context-select runs/context-plan.json --output runs/visual-selection.json`. The selector uses the saved plan and can run without the video file.

[Stage 2B report](docs/stage-2b-report.md) · [Model comparison](docs/stage-2b-model-comparison.md) · [Accuracy](docs/stage-2b-accuracy.md) · [Benchmarks](docs/stage-2b-benchmarks.md)

[Stage 2B.1 report](docs/stage-2b1-report.md) · [Stage 2B.1 accuracy](docs/stage-2b1-accuracy.md) · [Stage 2B.1 benchmarks](docs/stage-2b1-benchmarks.md)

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

## Preview and export

Put a reviewed FFmpeg and ffprobe pair on PATH or use a local `--media-config` file. The research build is supplied separately. The analysis and thumbnail commands can still use PyAV without that executable.

```powershell
& $python -m vectoclip media-probe runs/sample.mp4
& $python -m vectoclip media-capabilities
& $python -m vectoclip preview runs/sample.mp4 --time 2.2
& $python -m vectoclip export runs/sample.mp4 runs/exports/clip.mp4 --start 2.2 --end 5.4
& $python -m vectoclip media-validate runs/exports/clip.mp4
```

Use `--mode quick` for keyframe-aligned stream copy. Omit it for precise output. To request hardware use, specify `--provider amf` and `--codec h264`, `hevc` or `av1`. Unsupported configurations stop with a diagnostic unless you set `--fallback-cpu` or `--fallback-precise`. Use `preview --proxy --start START --end END` for on-demand playback media, and export from the original source.

Use `clip-plan` with a Stage 2C discovery report for original, refined or manually edited cuts. Send the result to `export-enqueue`, run the returned job ID with `export-run`, and inspect it with `export-status`. Add `--montage` to the plan to combine clips in the given order. A canceled or interrupted batch resumes with `export-run JOB --resume`.

[Stage 2D report](docs/stage-2d-report.md) · [Compatibility](docs/stage-2d-media-compatibility.md) · [Benchmarks](docs/stage-2d-export-benchmarks.md) · [Desktop and storage contract](docs/stage-2d-desktop-contract.md)
