# Stage 2B accuracy and candidate recall

## Protocol

The five previous held-out titles serve as regression material after Stage 2A. Two new shorts form the fresh split, with six provisional annotations frozen before contextual inference. The titles were inspected without model predictions and were never used to develop the prompt. Independent editors and inter-rater agreement data were unavailable. Home footage and a NASA podcast provide negative-only windows in the regression split. [Corpus and annotation workflow](../validation/README.md)

The comparisons reuse the Stage 2A matching protocol. Clips must have anchors inside reviewed windows, are clipped to those windows, and are greedily selected at 5%, 10% and 20% of reviewed time. Overall matches are one-to-one at temporal IoU ≥ 0.30. Category metrics also require category agreement. Quiet recall uses emotional annotations. AP is averaged over titles with positives. Negative-only windows count toward false positives and evaluated minutes. The production selector applies the percentage to the complete source and also uses overlap suppression and soft category allocation.

## Candidate recall ceiling

The pre-VLM diagnostic classifies a missing result by sample availability, proposal generation, boundaries, single-clip fit and rank under the inherited budget. All 12 regression labels had an in-event sampled frame and at least one time match in the original unbudgeted CLIP report. At 10%, three were selected. All nine misses had a matching proposal which could fit alone and ranked below intervals that consumed the allowance. Five of those nine also lacked a correct-category match in the full proposal list. There were no primary missing-frame, missing-proposal, boundary-only or individually overlong failures on this split.

| Broad candidate cap per title | Regression windows available | Regression proposals / feasible contexts | Fresh proposals / feasible contexts |
|---:|---:|---:|---:|
| 4 | 20 | 2/12 · 2/12 | 2/6 · 3/6 |
| 8 | 40 | 4/12 · 5/12 | 2/6 · 3/6 |
| 12 | 60 | 5/12 · 6/12 | 3/6 · 5/6 |
| 20 | 96 | 5/12 · 8/12 | 4/6 · 6/6 |
| 48 | 211 | 8/12 · 9/12 | 6/6 · 6/6 |
| 96 | 406 | 12/12 · 12/12 | 6/6 · 6/6 |

Counts are one-to-one maximum matches with the Balanced context radius and no final output cap. A feasible context permits an ideal subclip wholly inside both the context and the reference event, with enough duration to reach IoU 0.30. Frame sampling, inference, category correctness and editing requirements can each reduce actual recall. At the default eight-window cap, the regression contextual ceiling is 5/12. At twenty windows and the same radius, the ceiling is 8/12. Deep also uses a wider radius and additional samples. Reaching 85% requires at least 11 of the 12 events.

Under a separate ideal duration-only bound, a clip can occupy exactly 30% of its nonoverlapping reference annotation and match with no surrounding context. Regression budgets permit 8, 12 and 12 matches respectively. Fresh budgets permit 3, 5 and 6 matches. Five of six is 83.3%, so the 85% overall target is mathematically unavailable at 10% on this particular fresh split. Reserving the entire 10% allowance for quiet clips could fit 5/5 regression or 3/4 fresh quiet matches, enough for the 75% quiet target in either split. The report retains both development targets.

Both basketball events had earlier time matches at CLIP ranks 3 and 4. In *Sol Levante*, the opening cinematic event, magical action, aura entrance and sunrise were first covered at ranks 16, 26, 54 and 96 respectively. The quiet final reaction first had a match at rank 78. The earliest meeting of hands had its first match at rank 33. Candidate expansion and category correction address different parts of this error.

## Regression results

Qwen3-VL 2B BF16 reviewed up to eight windows per pool per title, using six ordered images and up to 230 generated tokens per attempt. The fixed and broad pools each had 40 entries, including shared contexts. The following cells show matches and mean AP at each budget.

| Pipeline | 5% matches · AP | 10% matches · AP | 20% matches · AP |
|---|---:|---:|---:|
| Stage 2A CLIP | 2/12 · .139 | 3/12 · .194 | 5/12 · .244 |
| Fixed CLIP | 2/12 · .139 | 3/12 · .194 | 3/12 · .194 |
| Fixed VLM | 2/12 · .139 | 2/12 · .139 | 2/12 · .139 |
| Fixed hybrid | 2/12 · .139 | 2/12 · .139 | 2/12 · .139 |
| Fixed hybrid with refinement | 1/12 · .028 | 2/12 · .111 | 2/12 · .111 |
| Broad CLIP | 1/12 · .083 | 2/12 · .111 | 3/12 · .194 |
| Broad VLM | 1/12 · .083 | 2/12 · .111 | 2/12 · .111 |
| Broad hybrid | 1/12 · .083 | 2/12 · .111 | 2/12 · .111 |
| Broad hybrid with refinement | 2/12 · .111 | 3/12 · .194 | 3/12 · .194 |

| Pipeline at 10% | Quiet | Precision | False positives/min | Mean IoU | Mean start / end error |
|---|---:|---:|---:|---:|---:|
| Stage 2A CLIP | 3/5 | 17.6% | 1.576 | .412 | 2.11 / 3.43 s |
| Fixed CLIP | 3/5 | 50.0% | .338 | .412 | 2.11 / 3.43 s |
| Fixed VLM and fixed hybrid | 2/5 | 50.0% | .225 | .457 | 3.03 / 1.05 s |
| Fixed hybrid with refinement | 1/5 | 50.0% | .225 | .542 | 1.83 / 1.65 s |
| Broad CLIP | 1/5 | 33.3% | .450 | .544 | 3.22 / 0.48 s |
| Broad VLM and broad hybrid | 1/5 | 66.7% | .113 | .544 | 3.22 / 0.48 s |
| Broad hybrid with refinement | 1/5 | 100% | 0 | .546 | 1.79 / 1.54 s |

| Category at 10% | Stage 2A CLIP recall · precision | Broad refined recall · precision |
|---|---:|---:|
| Aura | 0/1 · 0/2 | 0/1 · no picks |
| Action | 0/3 · no picks | 0/3 · no picks |
| Emotional | 3/5 · 3/6 | 0/5 · no picks |
| Cinematic | 0/3 · 0/9 | 1/3 · 1/3 |

The broad refined pass matched three intervals with zero time-based false positives, down from 14 at the same budget. Only one of its three picks also matched the assigned category. It found one of five quiet intervals by time compared with three for Stage 2A, and recovered no action or aura intervals. The observed results miss both development targets. The higher mean IoU and smaller start/end errors cover the matched intervals only. The 20% regression result trails Stage 2A by two events. Fixed-pool VLM reranking reduced recall from 3/12 to 2/12 at 10%.

A separately generated four-window broad plan analyzed 20 entries across the five titles. At 10% its hybrid matched 2/12 overall and 2/5 quiet with one false positive and .167 mean AP. With refinement it matched 1/12 and 1/5, with two false positives and .083 AP. The eight-window plan raised refined recall to 3/12. Four-window runs took 17.7–24.9 s per title and reused 13 of the 20 answers. Eight-window broad runs took 23.7–38.5 s with 15 cache hits across 40 entries. The comparison measures actual workloads with differing cache reuse. The candidate oracle reports coverage independently of those cache effects.

On the identical four-window regression plans, 4B hybrid also found 2/12 and 2/5 quiet at 10%, with two false positives and .167 AP. 4B refinement matched 1/12 and 1/5 quiet, with one false positive and .083 AP. The larger model assigned the correct emotional category to two hybrid matches, compared with one for 2B. [Model comparison](stage-2b-model-comparison.md)

## Fresh results

The frozen eight-window 2B configuration found zero of six fresh annotations with every contextual variant at all three budgets. At 10%, the full and fixed-pool CLIP rankings both found 3/6 overall and 2/4 quiet, with .417 mean AP. The fresh labels include four emotional events, one action and one cinematic event. At 10% the full CLIP result had one correctly categorized emotional match among three emotional picks, zero correctly categorized action or cinematic matches and no aura ground truth. It had one time-based false positive across 160 seconds. The two short films give limited genre coverage.

| Fresh pipeline | Matches at 5% / 10% / 20% | AP at 5% / 10% / 20% | False positives/min at 5% / 10% / 20% |
|---|---:|---:|---:|
| Stage 2A CLIP | 1/6 · 3/6 · 3/6 | .167 · .417 · .417 | .375 · .375 · 3.000 |
| Fixed CLIP | 1/6 · 3/6 · 3/6 | .167 · .417 · .417 | .375 · .375 · 1.500 |
| Broad CLIP | 1/6 · 2/6 · 2/6 | .167 · .250 · .250 | .375 · .375 · 1.500 |
| Fixed or broad VLM and hybrid | 0/6 · 0/6 · 0/6 | 0 · 0 · 0 | .375 · .750 · 1.125 |
| Fixed or broad hybrid with refinement | 0/6 · 0/6 · 0/6 | 0 · 0 · 0 | .375 · 1.125 · 1.125 |
| 4B broad VLM or hybrid | 1/6 · 1/6 · 1/6 | .167 · .167 · .167 | .375 · .375 · .375 |
| 4B broad hybrid with refinement | 0/6 · 1/6 · 1/6 | 0 · .167 · .167 | 0 · .375 · .375 |

At 10% the full CLIP pass had 75% time-based precision, mean IoU .472 and mean start/end errors of 3.00/1.49 s. The 2B contextual picks had zero precision and no matched IoU or boundary error. Nine of its 32 fixed and broad contextual entries failed validation twice, counting shared windows in each pool. Several accepted descriptions reused the prompt's word “aura” as a character, sometimes without a supported event.

On the same eight-window broad plans, 4B refinement found 1/6 overall and 1/4 quiet at 10%. Its two picks included one correct emotional match and one cinematic false positive. Precision was 50%, mean IoU .415 and mean start/end errors 3.90/1.88 s. Five of 16 responses failed validation after one retry. The gain over 2B was one fresh event, and both models missed the development targets.

## Factual observation check

A small manual spot check compared seven distinct validated 2B replies with their actual frames and citations. One invented an entrance on a dark archival shot with foliage. Two other replies used frame IDs that did not show the complete claimed change. One cited the first hand before the second became visible. The other described a character reveal visible in later frames and cited only the earlier sky effects. The archive and animation replies both echoed the prompt's definition of aura. A basketball reply repeated a name legible in the footage despite the instruction to avoid naming people. In that same window the model described game preparation and rejected the clip as ordinary, overlooking the jump shown by the later frames.

The seven-window spot check establishes examples of limitations. The corpus-wide factual error rate and resistance to deliberate text injection remain unmeasured. Schema validation verifies that cited IDs exist and intervals are consistent. The descriptions still require editorial review.

## Reproduce

Download the pinned corpus described in the validation notes and use the HIP Python environment from the README. The evaluation can rebuild CLIP reports or reuse the Stage 2A visual project and its matching report directory. Pass the printed run directory to `summarize`.

```powershell
python stage2b_eval.py run --split regression --prior-visual runs/stage2a-comparison/run-fc21c6652b4c --visual-project runs/stage2a-corpus.sqlite3 --warm
python stage2b_eval.py run --split fresh --warm
python stage2b_eval.py summarize $summaryPath
```

`stage2b_diagnostics.py` can inspect any single source from a visual report, matching SQLite project and annotation file. The outputs are local research artifacts.
