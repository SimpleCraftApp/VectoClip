# Stage 2C accuracy and editorial evaluation

## Protocol

The 11-title evaluation retains the nine Stage 2A through Stage 2B.1 titles as regression sources. The two additional titles and six frame-inspected annotations were committed in `aafa23c` before running the detector. They cover an animated soundtrack with effects and an overhead football clip. One assistant drafted the event and editorial spans. Independent validation is pending. [Frozen sources](../validation/stage2c.json) · [Review workflow](../validation/README.md)

The prior protocol uses 5%, 10% and 20% of each title's reviewed time, one-to-one temporal IoU ≥ .30, and separate category matching. The common greedy replay keeps comparable timing with the earlier stages. The diversity variants evaluate the same original or refined ranks using the bounded diversity selector. Initial event matching uses the narrower event annotations. Editorial boundary assessment uses the separate reference edit spans.

| Source split | Positives | Ideal 5% / 10% / 20% | CLIP proposal ceiling | With motion, cuts and quiet proposals | With optional audio proposals | Uniform proposal ceiling |
|---|---:|---:|---:|---:|---:|---:|
| Stage 2A | 12 | 8 / 12 / 12 | 12 | 12 | 12 | 10 |
| Stage 2B | 6 | 3 / 5 / 6 | 6 | 6 | 6 | 6 |
| Stage 2B.1 | 7 | 4 / 7 / 7 | 5 | 5 | 6 | 7 |
| Stage 2C new | 6 | 4 / 6 / 6 | 4 | 4 | 4 | 6 |

The proposal ceiling is a one-to-one match within the reviewed windows before duration selection. Ideal duration counts allow a perfect interval at the IoU threshold and exclude surrounding context. For the new split, both quiet events could fit mathematically at 10%. The football title had an overlapping-time opportunity under ideal boundaries. The evaluated methods did not retrieve it at that cap. It is a difficult low-detail view, and the provisional reference describes the left-goal action rather than certifying the goal outcome.

## Matched-duration and audio ablations

Each cell shows time matches at 5% / 10% / 20%. Visual uses CLIP’s visual margin from the same stored proposals. `Temporal` adds motion, transition and quiet discovery. `Audio score` uses that identical pool with acoustic bonuses. `Multimodal` additionally allows independently discovered audio proposals.

| Method | Stage 2A | Stage 2B | Stage 2B.1 | New |
|---|---:|---:|---:|---:|
| CLIP visual | 2 / 3 / 6 | 1 / 3 / 3 | 0 / 0 / 1 | 1 / 2 / 2 |
| CLIP temporal, greedy | 2 / 3 / 5 | 1 / 3 / 3 | 0 / 0 / 2 | 1 / 2 / 2 |
| CLIP temporal, diverse | 1 / 6 / 7 | 2 / 3 / 3 | 0 / 0 / 1 | 1 / 2 / 2 |
| Temporal, no audio | 2 / 3 / 5 | 1 / 3 / 3 | 0 / 0 / 2 | 1 / 2 / 2 |
| Same pool with audio score | 1 / 3 / 5 | 2 / 3 / 3 | 0 / 0 / 2 | 1 / 2 / 2 |
| Multimodal, greedy | 1 / 3 / 5 | 2 / 3 / 3 | 0 / 0 / 2 | 1 / 2 / 2 |
| Multimodal, diverse | 1 / 6 / 7 | 2 / 2 / 3 | 0 / 0 / 1 | 1 / 2 / 2 |
| Multimodal refined, greedy | 1 / 3 / 4 | 0 / 2 / 3 | 0 / 0 / 0 | 0 / 1 / 2 |
| Multimodal refined, diverse | 1 / 2 / 5 | 0 / 1 / 3 | 0 / 0 / 1 | 1 / 1 / 2 |
| Uniform midpoint sampling | 1 / 2 / 4 | 0 / 0 / 0 | 1 / 1 / 2 | 0 / 1 / 2 |
| Scene sampling | 0 / 1 / 1 | 1 / 1 / 1 | 0 / 1 / 3 | 0 / 0 / 2 |

For matched exposure we search per-title caps between 60% and 100% of the nominal cap and accept pairs whose actual selected time differs by at most 0.25 seconds. Selection sees time only. A title with no positive-duration pair is omitted from the matched comparison. At 10%, the temporal versus audio-score replay gave these results.

| Split | Titles matched | Temporal hits / FP / time | Audio-score hits / FP / time |
|---|---:|---:|---:|
| Stage 2A | 5/5 | 3 / 14 / 52.02 s | 3 / 14 / 52.10 s |
| Stage 2B | 2/2 | 3 / 1 / 15.27 s | 3 / 1 / 15.27 s |
| Stage 2B.1 | 2/2 | 0 / 6 / 13.03 s | 0 / 6 / 13.03 s |
| New | 1/2 | 2 / 3 / 9.91 s | 2 / 3 / 9.91 s |

The matched replay of temporal CLIP versus the expanded multimodal list likewise found equal event and false-positive counts at 10% on all paired titles. In the table below, the counts for each CLIP comparison cover only the titles paired with that baseline.

| Split | Titles paired with uniform | CLIP → uniform hits / FP / s | Titles paired with scene | CLIP → scene hits / FP / s |
|---|---:|---|---:|---|
| Stage 2A | 4/5 | 2 / 12 / 38.11 → 2 / 10 / 38.44 | 2/5 | 1 / 3 / 10.68 → 1 / 3 / 10.75 |
| Stage 2B | 2/2 | 1 / 4 / 13.78 → 0 / 4 / 13.90 | 1/2 | 0 / 2 / 6.97 → 1 / 1 / 7.00 |
| Stage 2B.1 | 1/2 | 0 / 1 / 3.28 → 0 / 1 / 3.50 | 2/2 | 0 / 4 / 9.11 → 0 / 3 / 9.15 |
| New | 1/2 | 2 / 3 / 9.91 → 1 / 2 / 9.87 | 1/2 | 2 / 3 / 8.88 → 0 / 3 / 8.79 |

At the nominal 10% cap across the new films, multimodal diversity found two events and one false positive at 10.56 seconds, the same counts and time as CLIP diversity. Uniform found one event and three false positives at 13.03 seconds. Scene selection found zero and three at 10.50 seconds. On the Stage 2B.1 films, each simple baseline found one event while the semantic methods missed all seven at the nominal cap. These results show that the advantage of semantic selection varies by source.

On the new titles, the greedy CLIP and multimodal results both matched one of two cinematic labels with the correct category. Neither matched the two action or two emotional labels with the correct category or found a quiet interval by time. The refined greedy pick matched one event by time with no category-correct match and had mean event IoU .623, compared with .569 across the two unrefined matches. Prior quiet recall at 10% for greedy CLIP and unrefined multimodal was the same, 3/5, 2/4 and 0/3. Neither development target was met in the new cohort.

Correct-category greedy matches at 10% were identical for temporal CLIP and unrefined multimodal. Overall time recall can include matches with a different category.

| Split | Aura | Action | Emotional | Cinematic |
|---|---:|---:|---:|---:|
| Stage 2A | 0/1 | 0/3 | 3/5 | 0/3 |
| Stage 2B | no labels | 0/1 | 1/4 | 0/1 |
| Stage 2B.1 | 0/1 | no labels | 0/3 | 0/3 |
| New | no labels | 0/2 | 0/2 | 1/2 |

## Acoustic evidence and custom search

The audio lane found a rise around 14.25 s in *Mira's Journal*. Its proposed interval matched a reference reveal the visual and temporal pools missed. It ranked below the selected output. On *Gran Dillama*, selected audio-only proposals clustered near soundtrack changes and cutaways. They did not add a matching event beyond the visual pool. The football clip provided no independent audio proposal at medium sensitivity. In the routine podcast, the audio lane proposed 37 windows across the source from rises and transients. A speech energy change alone did not establish an editorial highlight.

The soundtrack and speech experiments measure aligned acoustic patterns. There were no verified standalone crowd, cheering, impact or combat-sound labels. Music and speech delivery are possible sources of the observed modulation. The features leave sound-event identity unresolved. A synthetic stationary-loud control remained below the transient threshold, and an injected pulse produced a local peak. Explicitly silent sources preserved the nonaudio results.

The query for the sunrise above a planet's horizon in *Sol Levante* selected 161.458–163.458 s at IoU .571 with two distractors. The CLIP and audio-assisted searches produced the same list from the same query-specific report. The audio lane introduced no unrelated candidates in this custom test.

## Boundary quality

For the four matching original proposals in *Gran Dillama*, pair each proposal with its own refinement before selection. Mean IoU against the provisional editorial span increased from .306 to .489. The refined intervals were 3.90–6.33 seconds, compared with 2.55–4.03 seconds originally. Full annotated event retention increased from zero to one of four. The soccer file had no qualifying original proposal for the pairwise comparison.

At 10% automatic selection on the new split, unrefined multimodal chose two matches in 9.91 s and refinement chose one in 10.48 s. The new selected clip matched .479 of its provisional editorial span. None of those delivered intervals covered the entire corresponding annotated event. At 20% both found two events, and mean editorial IoU was .305 unrefined and .503 refined. These are provisional cut comparisons. They support offering editable boundaries alongside the originals and leaving human usefulness validation pending.
