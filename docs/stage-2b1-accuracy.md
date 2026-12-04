# Stage 2B.1 accuracy

## Evaluation design

The five Stage 2A held-out titles and two Stage 2B films are separate regression groups. A new split contains seven provisional annotations across two films. Source digests, reviewed windows and labels were committed in `18adb3b` before detector scoring on either new title. Source inspection and candidate review were performed by the assistant. Independent reviewers were unavailable. [Evaluation manifest](../validation/stage2b1.json) · [Human review workflow](../validation/README.md#independent-candidate-review)

We preserve the Stage 2A evaluator and its 5%, 10% and 20% allowances, one-to-one matches at temporal IoU ≥ 0.30, and separate category and quiet recall. The main comparison uses the same greedy fitting rule for every ranking. The diversity row applies the alternative selector to the same bounded ranking. We report actual unique selected time alongside false positives. An additional replay caps each title at the time actually used by Stage 2B refinement. Original whole intervals can leave a method short of this cap, so the replay reports actual time again.

The candidate oracle matches both candidate boundaries and feasible subclips within a context. It scopes anchors and intervals to reviewed windows and gives the context oracle a 1.5-second clip floor. It uses maximum one-to-one matches before any export budget. The separate duration-only bound keeps the original ideal IoU calculation and ignores model availability and editorial context. Candidate planning and selection never see reference labels.

## Why Stage 2B underperformed

| Stage 2A regression at 10% | Time hits | Quiet hits | False positives | Used time / allowance |
|---|---:|---:|---:|---:|
| Full CLIP | 3/12 | 3/5 | 14 | 52.02 / 53.29 s |
| Same fixed pool ranked by CLIP | 3/12 | 3/5 | 3 | 20.93 / 53.29 s |
| Old fixed hybrid | 2/12 | 2/5 | 2 | 14.80 / 53.29 s |
| Old broad refined hybrid | 3/12 | 1/5 | 0 | 14.00 / 53.29 s |

Five fixed-pool regression proposals matched an annotation before final budgeting. The earlier Qwen gate discarded three of those five. It marked both basketball matches ordinary and rejected a quiet *Hands* reply after validation retries. On the two Stage 2B films, it discarded all three matching fixed-pool proposals. One was labeled ordinary and two failed validation. Category assignment caused a separate error: one of the earlier refined regression method's three time hits also had the correct category.

The early adaptive experiment made the cap-dependent lane buckets overly restrictive. The Stage 2A contextual oracle improved from 5/12 in 40 legacy reviews to 6/12 in 37 adaptive reviews at the eight-window cap. On the Stage 2B films it fell from 3/6 to 1/6. Increasing the cap could also change previously selected windows. The final planner keeps a stable prefix and reserves its first three slots for high-ranked visual proposals.

## Prompt experiments and factual review

On the same eight basketball windows with Qwen3-VL 2B, the expanded example-free classification-first prompt validated 1/8 and the expanded observation-first prompt validated 0/8. Most failures were inconsistent scores or malformed intervals. The six-field prompts both validated 8/8. Neither copied the old placeholder event in those eight replies. The compact classification-first variant found one positively classified action context. Both compact prompts described the annotated jump window as routine. The automatic evaluation uses compact classification-first with its frozen recipe. The observation-first prompt remains available for comparison.

In a manual spot check of the first four identical basketball contexts, the legacy prompt claimed a player picked up a basketball in cited frames that showed him bending over his belongings. The compact classification-first reply described the bag instead. It also described dribbling and shot preparation in another context where the cited frames showed a contested jump and subsequent play. Speech remained unverifiable from still frames, and the observation-first response repeated a visible name in one reply. The smaller schema improved structural validity and removed the sampled example copying. This review provides no evidence of a general factual accuracy gain or of reliable negative evidence. Ordinary and insufficient replies therefore cannot remove visual candidates in the advisory modes.

The original planned fresh asset *Big Buck Bunny* was excluded before scoring because the pinned PyAV build failed decoding its Theora stream. *Mira's Journal* was frozen alongside *Little Hope* before their evaluation. The replacement and original source did not contribute to tuning on new-title predictions.

## Candidate-cost comparison

Each cell shows windows reviewed or available, followed by feasible contextual matches. The matching rule is the same for both plans. Counts at 12 and 20 are planning work only.

| Maximum per title | Stage 2A legacy | Stage 2A adaptive | Stage 2B legacy | Stage 2B adaptive |
|---:|---:|---:|---:|---:|
| 4 | 20 · 2/12 | 20 · 4/12 | 8 · 3/6 | 8 · 2/6 |
| 8 | 40 · 5/12 | 40 · 5/12 | 16 · 3/6 | 16 · 4/6 |
| 12 | 60 · 6/12 | 52 · 6/12 | 24 · 5/6 | 17 · 4/6 |
| 20 | 96 · 8/12 | 59 · 7/12 | 40 · 6/6 | 17 · 4/6 |

At eight windows, original proposal coverage changed from 4/12 to 3/12 on the Stage 2A titles and from 2/6 to 3/6 on the Stage 2B titles. The adaptive cap improved low-budget contextual coverage on Stage 2A and reduced review count for the same six theoretical matches at 12. It gave up some high-cap coverage on both older splits. The ideal duration-only ceiling at a 10% allowance is 12/12 for the Stage 2A titles and 5/6 for the Stage 2B titles.

## Regression comparisons

| 10% method | Stage 2A events · quiet | Stage 2A FP · used seconds | Stage 2B events · quiet | Stage 2B FP · used seconds |
|---|---:|---:|---:|---:|
| Full CLIP, greedy | 3/12 · 3/5 | 14 · 52.02 | 3/6 · 2/4 | 1 · 15.27 |
| Stage 2B broad CLIP shortlist | 2/12 · 1/5 | 4 · 21.11 | 2/6 · 1/4 | 1 · 11.25 |
| Stage 2B broad Qwen hybrid | 2/12 · 1/5 | 1 · 12.03 | 0/6 · 0/4 | 2 · 6.22 |
| Stage 2B broad Qwen refinement | 3/12 · 1/5 | 0 · 14.00 | 0/6 · 0/4 | 3 · 7.35 |
| Adaptive CLIP shortlist | 1/12 · 1/5 | 4 · 15.66 | 2/6 · 1/4 | 2 · 15.27 |
| Compact Qwen with old filter | 2/12 · 1/5 | 3 · 16.52 | 1/6 · 0/4 | 1 · 7.75 |
| Old evidence with bounded fallback | 3/12 · 3/5 | 14 · 52.02 | 3/6 · 2/4 | 1 · 15.27 |
| Positive-only boost | 3/12 · 3/5 | 14 · 52.02 | 3/6 · 2/4 | 1 · 15.27 |
| Bounded bonus | 3/12 · 3/5 | 14 · 52.02 | 2/6 · 2/4 | 2 · 15.27 |
| Guarded refinement | 3/12 · 3/5 | 14 · 52.02 | 2/6 · 2/4 | 3 · 15.76 |
| Full CLIP, diverse | 6/12 · 3/5 | 9 · 52.65 | 3/6 · 2/4 | 2 · 15.70 |
| Bounded bonus, diverse | 6/12 · 3/5 | 9 · 52.65 | 3/6 · 2/4 | 1 · 15.58 |

At 10%, the selectors had 53.29 seconds available on the Stage 2A titles and 16.00 on the Stage 2B titles. The diversity control raised Stage 2A recall and lowered false positives at nearly equal selected time. It produced the same Stage 2A outcome with CLIP alone. Mean AP rose from .194 to .440. At 5%, the same selector reduced recall from 2/12 to 1/12 and missed both quiet hits. At 20% it recovered 7/12 versus 5/12 with greedy CLIP and retained 3/5 quiet. On the Stage 2B titles, the bounded greedy method lost a match at the same 15.27 seconds as CLIP. Diversity restored that match and preserved quiet recall, with 0.31 seconds more selected time.

Guarded refinement had no time-recall advantage at 10%. Under the tighter per-title caps derived from the old refined method, old refinement had 3/12 matches in 14.00 seconds. Full CLIP and bounded each had 2/12 in 12.71 seconds. On the Stage 2B titles all three found zero at roughly seven seconds. Those results preserve a limited advantage for the earlier refinement on one low-output operating point.

## New source results

| Review cap per title | Legacy reviews · feasible contexts | Adaptive reviews · feasible contexts |
|---:|---:|---:|
| 4 | 8 · 2/7 | 8 · 2/7 |
| 8 | 16 · 4/7 | 15 · 3/7 |
| 12 | 24 · 3/7 | 19 · 5/7 |
| 20 | 39 · 6/7 | 20 · 5/7 |

The ideal duration-only ceiling is 4/7 at 5% and 7/7 at both 10% and 20%. At the measured eight-window configuration, the adaptive shortlist contained one original proposal that could match and three theoretically usable contexts. The full visual pool contained a matching proposal for five labels. *Mira's Journal* lacked visual matches for its opening two reveals. Other matching proposals were eligible under bounded ranking and lost at final selection. These are separate discovery and selection failures.

| Method | 5% events · FP | 10% events · FP · used seconds | 20% events · FP |
|---|---:|---:|---:|
| Full CLIP, greedy | 0/7 · 2 | 0/7 · 5 · 12.49 s | 2/7 · 9 |
| Positive boost, bounded, or guarded | 0/7 · 2 | 0/7 · 5 · 13.52 s | 2/7 · 9 |
| Full CLIP or bounded with diverse selection | 0/7 · 3 | 0/7 · 6 · 13.84 s | 1/7 · 9 |
| Compact Qwen with old filter | 0/7 · 2 | 0/7 · 4 · 10.71 s | 1/7 · 6 |

All methods missed the three quiet annotations at 10%. At 20%, greedy CLIP and the three new advisory ranks found one quiet event. The new split leaves both long-term targets unmet and gives no evidence of higher delivered recall per Qwen window. The 12-window candidate oracle shows a coverage benefit from the adaptive order, but that cap was evaluated without model inference.

## Custom search

The *Sol Levante* query asked for the sun rising above the curved horizon of a planet. A plan made from that exact CLIP query placed the annotated sunrise first. Both checkpoints described the sunrise but assigned its context to `ordinary`. 2B accepted all four replies and 4B accepted one. The other 4B outputs failed validation. Without the query guard, 2B also added one unrelated coverage window. The final guard restricts this matched-query rerank to its CLIP proposals.

The 2B warm command reused all four answers and returned 161.458–163.458 s at IoU .571, along with two false positives. A replay of 4B's saved evidence with the same guard selected the same three intervals. The match comes from custom CLIP fallback. The models failed to independently classify the correct custom event, and increasing checkpoint size did not fix the issue.
