# Stage 2C Windows benchmarks

The reference is Windows 11 x64, Ryzen 7 9700X and Radeon RX 9070 XT 16 GB. CLIP FP16 uses native HIP `7.17.26434` with PyTorch `2.15.0+rocm10.2.0`. The checkpoint revision is `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`, and the weight SHA-256 is `a63082132ba4f97a80bea76823f544493bffa8082296d62d71581a4feff1576f`. The audio, candidate ranking and editing operations run on the CPU. [Model lock](../model-lock.json)

## Corpus

| Work | Observed time | Resources |
|---|---:|---|
| Reused visual jobs, nine prior titles | 0.29–1.34 s worker wall time per title | 49–58 MiB peak process working set, no new GPU allocation |
| Audio analysis on nine sound-bearing titles | 0.05–0.80 s per title | Cached half-second summaries, no stored audio samples |
| Fresh HIP *Gran Dillama* | 20.92 s wall | 2.08 GiB peak RAM, 0.375 GiB HIP allocated |
| Fresh HIP overhead football | 17.08 s wall | 1.97 GiB peak RAM, 0.375 GiB HIP allocated |
| Eight discovery modes plus refinement | 0.004–0.087 s per title | Existing SQLite, no model setup |

The two fresh jobs occupied about 1.17 MiB combined in the analysis database. The generated Gran Dillama review is about 30 KB of HTML and embedded report data. Browser playback uses the original local source.

## Long analysis and interruption recovery

The 44:03.541 NASA benchmark used two isolated copies of an existing Fast HIP visual project. The clean pass read the existing visual checkpoints and computed 5,288 audio bins in 4.83 seconds. Full worker wall time was 5.28 seconds. A warm pass took 0.45 seconds with both caches reused. The independent discovery CLI took 0.42 seconds on that project.

The worker was killed after reporting its first 64 committed audio bins. Restart kept the visual results and rebuilt the incomplete audio stage from the beginning. It matched all clean audio rows and returned identical visual rankings. Restart wall time was 5.39 seconds. Each completed test project used 7.17 MiB. The existing visual seed was 6.22 MiB and remained untouched. The difference includes audio rows and additional saved results.

The cold native fixture analyzed 13 visual samples and reported missing audio, using 10.86 s of engine time and about 2.06 GiB RAM. A separate CPU fixture read silent media on `C:` and wrote its project, discovery result and review page to `D:`, selecting one 4.0-second clip. The automated suite covers silence, rhythmic background level, cache gaps, custom isolation, clip bounds and local review publishing. The browser review was exercised in Edge at desktop and narrow widths, with local preview, saved edits, a missed event and downloaded JSON.

## Reproduce

```powershell
python stage2c_eval.py run --split all --output-dir runs/stage2c-eval
python stage2c_eval.py summarize $summaryPath
python stage2c_benchmark.py runs/corpus/nasa.webm --seed-project $visualOnlyLongProject
```

The recovery script expects the matching Fast, two-second, batch-16 native HIP visual project before audio collection. The evaluation runner accepts separate projects for each split. Specify `--media` and `--output-dir` to place benchmark assets and reports elsewhere. Projects, model caches and temporary storage remain configurable through CLI paths and the documented environment variables.
