# Stage 1 accuracy

## Corpus and protocol

The corpus includes the Japanese 2D anime short *Tanuki Musume Ponko* by zokune, the dialogue-free stop-motion short *Elegy* by Kenta Hiraku, Wildfire Games' *0 A.D.* gameplay preview, and Blender Foundation's live-action/VFX short *Tears of Steel*. The NASA *Hangout in Yuma; Orion Chute Test!* broadcast supplies extended ordinary-footage negatives and the long-form endurance test. Files were processed locally. [Source URLs, licenses and SHA-256 digests](../validation/sources.json)

One reviewer labeled 11 positive intervals from sampled and then more closely inspected frames, before reading the ranking outputs. The annotation JSON files record the reviewed portions, including title cards, routine pans, browsing and quiet encounters. The four positive-bearing titles have five minutes of reviewed windows in total. Three ordinary, interview-only windows from the NASA broadcast cover another 3.5 minutes. No recall metric is defined for the NASA slice. Predictions outside reviewed windows are excluded from these accuracy calculations.

The engine analyzed each entire positive-bearing title using the balanced profile on HIP FP16. The four modes reranked the same frames with threshold 0.025, top 50 per title and suppression shared across categories. A prediction enters evaluation when its center sample lies in a reviewed window. A ranked prediction matches at most one unclaimed interval at temporal IoU ≥ 0.30. Precision and recall are pooled, AP averages the per-title AP values, and boundary errors apply to matched candidates. This screening threshold is permissive and no candidate-duration budget was imposed.

## Results

| Mode | Recall | Precision | Mean AP | Unmatched candidates | False positives per reviewed minute | Mean matched IoU | Mean start / end error |
|---|---:|---:|---:|---:|---:|---:|---:|
| Visual | 7/11 | 7/33 | 0.395 | 26 | 5.2 | 0.553 | 1.57 / 1.45 s |
| Visual + temporal and motion | 7/11 | 7/27 | 0.427 | 20 | 4.0 | 0.504 | 1.79 / 1.36 s |
| Visual + audio | 7/11 | 7/33 | 0.395 | 26 | 5.2 | 0.553 | 1.57 / 1.45 s |
| Full | 7/11 | 7/30 | 0.417 | 23 | 4.6 | 0.504 | 1.79 / 1.36 s |

| Title | Full mode matches | Full mode precision | Full mode AP | Correct category among matches |
|---|---:|---:|---:|---:|
| *0 A.D.* | 1/1 | 1/11 | 0.500 | 1/1 |
| *Elegy* | 1/2 | 1/1 | 0.500 | 1/1 |
| *Tanuki Musume Ponko* | 2/4 | 2/9 | 0.333 | 1/2 |
| *Tears of Steel* | 3/4 | 3/9 | 0.333 | 1/3 |

Temporal scoring suppressed six unmatched candidates and improved average ranking precision. It also moved some matching windows away from the annotated boundaries, especially in *Ponko*. Audio alone made no difference to the evaluated matches and aggregate metrics of the four shorter titles. Adding audio to temporal ranking reintroduced three unmatched candidates in the *0 A.D.* clip and reduced *Tears of Steel* AP from 0.375 to 0.333. The gated audio bonus still elevates soundtrack and loud but ordinary activity in some cases. Keeping visual-plus-temporal as the next comparison baseline makes that effect measurable.

The stop-motion hand-off matched despite low motion. Three of the four emotional labels were missed, including Ponko's quiet reactions and the live-action bridge confrontation. The origami bird taking flight was also missed. The model retrieved striking imagery more reliably than context-dependent reactions. Wider context, targeted negatives and independent annotations are needed before drawing genre-wide conclusions.

On the NASA negative windows, top 500 left no truncation because each mode produced fewer than 500 candidates over the full broadcast. Visual, temporal, audio and full emitted 24, 23, 25 and 24 candidates inside the three reviewed negative windows, respectively. The resulting false-positive rates were 6.86, 6.57, 7.14 and 6.86 per minute. A custom search for a descending parachute excluded all predictions in these negative windows, and generated no new visual embeddings. This search was a cache and prompt-routing check without annotated positive recall.

## Reproduction

Download verified source versions from the manifest without copying media into Git:

```powershell
New-Item -ItemType Directory -Force runs/corpus | Out-Null
$sources = Get-Content validation/sources.json -Raw | ConvertFrom-Json -AsHashtable
foreach ($item in $sources.GetEnumerator()) {
    $path = Join-Path runs/corpus $item.Key
    if ((Test-Path $path) -and (Get-FileHash $path).Hash -eq $item.Value.sha256) { continue }
    curl.exe --fail --location --retry 1 -A "VectoClipStage1/1.0 (local benchmark)" $item.Value.download -o "$path.part"
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash "$path.part").Hash -ne $item.Value.sha256) {
        throw "Invalid download for $($item.Key)"
    }
    Move-Item -LiteralPath "$path.part" -Destination $path -Force
}
python stage1_benchmark.py runs/corpus/ponko.webm --device hip16 --ablations --top 50 --annotations validation/ponko.json
python stage1_benchmark.py runs/corpus/nasa.webm --device hip16 --profile long --ablations --top 500 --annotations validation/nasa.json
```

Use PowerShell 7 for `ConvertFrom-Json -AsHashtable`. Run the same first command with the matching media/annotation paths for *0 A.D.*, *Elegy*, and *Tears of Steel*. Benchmark wall times vary with source caching, cold HIP startup and concurrent host work.
