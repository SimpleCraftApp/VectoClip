# Stage 2A accuracy

On the five held-out titles, CLIP context retrieval improved candidate recall from **2/12 to 3/12** at the 10% time budget. Quiet/emotional recall improved from **1/5 to 3/5**. Mean AP increased from 0.069 to 0.194, with three additional false positives. Both the 85% overall and 75% quiet targets were missed. SigLIP 2 context retrieval found 2/12 overall and 1/5 quiet events at the same budget.

## Protocol

Three inherited titles form development, *Tears of Steel* is a separate calibration title, and the sports, *Hands*, archival home movie, NASA podcast, and *Sol Levante* titles are held out by source. The held-out set has 12 positive intervals and 532.9 seconds of reviewed windows. The new labels were drafted from frame inspection by the assistant before examining predictions. No independent human annotations, agreement scores, or broad genre guarantees are available. [Sources and annotation workflow](../validation/README.md)

The Stage 1 visual-plus-temporal comparison uses its original prompts, threshold 0.025 and overlap rule. The context variant uses its frozen ensembles, threshold 0.012 and visual-plus-temporal scoring. No per-title threshold was fitted. Each model uses the same sampled frame timestamps and normalized cosine within its own embedding space. Score distributions are model-specific.

The evaluator takes candidates in rank order, restricts centers to reviewed windows, clips reported intervals to those windows, and adds whole intervals while their union fits the title's 5%, 10% or 20% allowance. A candidate that does not fit is skipped. The pool contains up to 500 candidates per source. Matches are one-to-one at temporal IoU ≥ 0.30. Overall recall and precision match by time. Per-category matching also requires the category to agree. AP is the mean of title AP over titles with positives. Negative-only titles contribute to precision and false positives. The engine also has a source-duration budget with a quiet reservation, while the reported comparison applies this common greedy budget rule to all ranks.

## Held-out metrics

| Method | Budget | Recall | Quiet recall | Precision | Mean AP | False positives/min | Mean IoU | Mean start/end error |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Stage 1 CLIP | 5% | 1/12 | 0/5 | 12.5% | .028 | .79 | .335 | 4.29 / 0.08 s |
| Stage 1 CLIP | 10% | 2/12 | 1/5 | 15.4% | .069 | 1.24 | .374 | 2.90 / 1.79 s |
| Stage 1 CLIP | 20% | 3/12 | 2/5 | 13.0% | .085 | 2.25 | .434 | 2.26 / 1.53 s |
| Context CLIP | 5% | 2/12 | 2/5 | 25.0% | .139 | .68 | .457 | 3.03 / 1.05 s |
| Context CLIP | 10% | 3/12 | 3/5 | 17.6% | .194 | 1.58 | .412 | 2.11 / 3.43 s |
| Context CLIP | 20% | 5/12 | 3/5 | 14.3% | .244 | 3.38 | .438 | 2.08 / 2.61 s |
| Context SigLIP 2 | 5% | 1/12 | 0/5 | 14.3% | .056 | .68 | .458 | 3.52 / 0.01 s |
| Context SigLIP 2 | 10% | 2/12 | 1/5 | 11.1% | .097 | 1.80 | .408 | 2.12 / 2.60 s |
| Context SigLIP 2 | 20% | 3/12 | 1/5 | 7.5% | .111 | 4.17 | .481 | 1.73 / 1.85 s |

At 10% Stage 1 CLIP used 39.33 of 53.29 available seconds, context CLIP used 52.02 seconds, and SigLIP 2 used 51.13 seconds. All methods stayed within each title's allowance. The gain partly reflects greater use of the budget.

| Category at 10% | Stage 1 CLIP matches / positives, precision, AP | Context CLIP matches / positives, precision, AP | Context SigLIP 2 matches / positives, precision, AP |
|---|---|---|---|
| Aura | 0/1, 0/4, .000 | 0/1, 0/2, .000 | 0/1, 0/5, .000 |
| Action | 0/3, 0/1, .000 | 0/3, no action picks, .000 | 0/3, 0/5, .000 |
| Emotional | 1/5, 1/3, .083 | 3/5, 3/6, .528 | 1/5, 1/4, .083 |
| Cinematic | 0/3, 0/5, .000 | 0/3, 0/9, .000 | 0/3, 0/4, .000 |

The two context CLIP emotional misses were the initial quiet meeting of palms in *Hands* and the pale character opening their eyes in *Sol Levante*. Neither had an anchor inside its ground-truth interval at 10%. Two sustained clasp shots in *Hands* matched, with several seconds of boundary error. This suggests separating reaction recognition from clip refinement. The anime model comparison also exposed a category error. SigLIP 2 recovered the magical strike by time, but did not label it action. On the ordinary home and podcast windows, context CLIP returned seven false positives and SigLIP 2 returned eight at 10%.

## Backward comparison and custom prompts

On the four original positive-bearing Stage 1 titles, the original top-50 comparison reproduced the Stage 1 visual-plus-temporal result of 7/11 with 20 false positives. Context CLIP yielded 8/11 with 54 false positives under the same top-50 protocol. On the separate *Tears of Steel* calibration title at 10%, legacy CLIP found 1/4, while both context models found 0/4. At 20%, legacy found 2/4, context CLIP found 0/4, and context SigLIP 2 found 1/4. False-positive reduction and cross-title robustness remain open.

A cached visual-only ablation on the calibration title found 0/4 for both rankers at 10%. Adding temporal evidence gave Stage 1 its one match and reduced false positives from three to one. The new context ranker stayed at zero matches and four false positives in both visual and temporal mode. This indicates that changing temporal weights alone would not explain the calibration regression.

Custom results at top five show the value and limits of targeted text. Both models found the two annotated basketball beats using the basketball-specific prompt, although neither found them in the 10% automatic ranking. Both ranked the targeted *Sol Levante* sunrise first. For the hand-clasp query, CLIP found 0/3 and SigLIP 2 found 1/3. These few domain-specific queries do not justify making SigLIP 2 mandatory.

## Reproduce

```powershell
python stage2a_eval.py run --warm --custom --output-dir runs/stage2a-comparison
$run = Get-ChildItem runs/stage2a-comparison -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python stage2a_eval.py summarize (Join-Path $run.FullName "summary.json") --split heldout
```

Use the directory printed by your run if another benchmark is writing to the same output root. See the [benchmark report](stage-2a-benchmarks.md) for matching-frame enforcement and the sampling and precision checks.
