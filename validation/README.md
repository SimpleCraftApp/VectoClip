# Evaluation corpus and annotation workflow

[Stage 2A's manifest](stage2a.json) assigns each source title and all its reviewed windows to one split. Development uses three familiar Stage 1 sources, calibration uses a separate Stage 1 title, and held-out evaluation uses five new source titles. [The Stage 1 manifest](sources.json) supplies provenance and download URLs for inherited sources. The new titles cover a sports game, home footage, a video podcast, a dialogue-free anime short, and a live-action short built around restrained gestures.

[Stage 2B's manifest](stage2b.json) adds two animation shorts that were not used to develop the detector. Provisional frame-inspected annotations were frozen before running Qwen on these titles. Independent annotations were unavailable. The earlier held-out split serves as regression data for Stage 2B.

## Acquire the pinned sources

Use `validation/stage2b.json` as the manifest in the acquisition loop for the fresh Stage 2B titles.

Run in PowerShell 7 from the repository root. Downloaded videos stay in the ignored `runs` directory. Read each source's licensing page before distributing any media.

```powershell
New-Item -ItemType Directory -Force runs/corpus | Out-Null
$original = Get-Content validation/sources.json -Raw | ConvertFrom-Json -AsHashtable
$catalog = Get-Content validation/stage2a.json -Raw | ConvertFrom-Json -AsHashtable
foreach ($item in $catalog) {
    $path = Join-Path runs/corpus $item.file
    if ((Test-Path $path) -and (Get-FileHash $path).Hash -eq $item.sha256) { continue }
    $url = $item.download
    if (-not $url) { $url = $original[$item.file].download }
    curl.exe -fsSL -A "VectoClipStage2A/1.0 (local research)" $url -o "$path.part"
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash "$path.part").Hash -ne $item.sha256) {
        throw "Could not verify $($item.file)"
    }
    Move-Item -LiteralPath "$path.part" -Destination $path -Force
}
```

## Review and label

1. Pick the reviewed windows and freeze the title-level split before viewing model output. Include ordinary activity that can visually resemble the target. Use playback and a contact sheet to check start/end points.
2. For each reviewed window, record `start_s`, `end_s` and a note. Store a separate `highlights` list, with `start_s`, `end_s`, `category` and an observation. Use `aura`, `action`, `emotional` or `cinematic`. An empty list marks a negative-only evaluation slice. Use source-relative seconds and keep intervals within their reviewed window.
3. Ask at least two human reviewers to work independently from the source, without retrieval scores or each other's labels. Preserve their original label files and adjudicate disagreements into a separate reference set. Record reviewer independence and agreement. Stage 2A's new labels were drafted from frame inspection by the assistant, without independent human review or agreement estimates. The timestamp boundaries and editorial categories are provisional.
4. Freeze the revised annotation revision before rerunning evaluation. Always assign alternate renditions, excerpts and recuts of a source to the same split.

```powershell
python stage2a_eval.py inspect runs/corpus/hands.webm --start 74 --end 100 --step 1 --output runs/hands-review.jpg
python stage2a_eval.py run --split heldout --warm --custom
```

For extended stories with no single editorial boundary, annotate meaningful events rather than every frame of a scene. Record low-motion and action distinctions in notes. Categories describe a local editorial use, and podcast labels assess visual events rather than the value of what was said.
