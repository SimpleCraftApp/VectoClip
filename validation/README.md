# Evaluation corpus and annotation workflow

[Stage 2A's manifest](stage2a.json) assigns each source title and all its reviewed windows to one split. Development uses three familiar Stage 1 sources, calibration uses a separate Stage 1 title, and held-out evaluation uses five new source titles. [The Stage 1 manifest](sources.json) supplies provenance and download URLs for inherited sources. The new titles cover a sports game, home footage, a video podcast, a dialogue-free anime short, and a live-action short built around restrained gestures.

[Stage 2B's manifest](stage2b.json) adds two animation shorts that were not used to develop the detector. Provisional frame-inspected annotations were frozen before running Qwen on these titles. Independent annotations were unavailable. The earlier held-out split serves as regression data for Stage 2B.

[Stage 2B.1's manifest](stage2b1.json) adds *Little Hope* and *Mira's Journal*. Commit `18adb3b` freezes the titles, media digests, reviewed windows and provisional annotations before detector scoring. Both earlier splits are regression data for Stage 2B.1. For these sources, substitute `validation/stage2b1.json` in the acquisition loop below.

[Stage 2C's manifest](stage2c.json) adds *Caminandes: Gran Dillama* and an overhead amateur football clip. Commit `aafa23c` freezes these sources and provisional event and editorial ranges before detector scoring. Substitute `validation/stage2c.json` in the acquisition loop. Earlier splits are regression data for this stage.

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

## Independent candidate review

Have reviewers label complete windows before displaying scores, categories or model explanations. Use `python stage2a_eval.py inspect` to make a timestamped contact sheet, and play the original video around the draft endpoints. Record an observable change and the minimum editorially usable start and end. Mark genuinely ambiguous scenes as a separate note. Preserve negative-only windows.

On a separate pass, sample candidates in a fixed order from each method with model identity and rank hidden. Export the exact ordered frames with `python -m vectoclip extract` or open the cached JPEG bundle. First review visible content, then reveal the model description and cited frame IDs. Record a status for each field using `supported`, `contradicted`, `unverifiable`, or `copied prompt`. Mark the evidence complete only if the cited frames show all material parts of the claim. Record category agreement and acceptable edit bounds separately. Publish denominators and assistant-versus-human provenance, keep both independent reviewers' original records, and resolve disagreements without moving other titles between splits.

## Stage 2C local clip review

Generate a saved discovery JSON and pass it with the original media to `python -m vectoclip review` using an HTML output path. Open that report in Edge or another browser that plays the source codec. Select the same local video. For the first pass use **Source only** and mark independently found events. For the second pass compare **Automatic picks**, **Editable candidates** and **Original ranked candidates**. Preview an interval, use the playback-time buttons to adjust it, then record the corrected category, useful or irrelevant decision and reason. Export review JSON before closing the file. Label and judge candidate usefulness in separate passes, and preserve each reviewer's exported decisions before adjudicating.

The review JSON contains timestamps and decisions, with the report's source digest. To build evaluation labels, specify disjoint complete review windows and convert accepted independently found events to `highlights`. Record the minimum useful surrounding clip in `editorial_start_s` and `editorial_end_s`. Freeze the adjudicated source manifest and annotations before tuning. Use the report with private local footage by selecting the original file in the browser. The HTML and exported decisions can stay in any local storage directory.

```powershell
python stage2a_eval.py inspect runs/corpus/hands.webm --start 74 --end 100 --step 1 --output runs/hands-review.jpg
python stage2a_eval.py run --split heldout --warm --custom
```

For extended stories with no single editorial boundary, annotate meaningful events rather than every frame of a scene. Record low-motion and action distinctions in notes. Categories describe a local editorial use, and podcast labels assess visual events rather than the value of what was said.
