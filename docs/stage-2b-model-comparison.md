# Stage 2B model comparison

## Checkpoints and runtime

| Model | Revision | Weight size | License |
|---|---|---:|---|
| Qwen3-VL-2B-Instruct | `89644892e4d85e24eaac8bacfd4f463576704203` | 4,255,140,312 bytes | Apache-2.0 |
| Qwen3-VL-4B-Instruct | `ebb281ec70b05090aa6165b016eac8ec08e71b17` | 8,875,719,344 bytes | Apache-2.0 |

The two models use the same processor interface and native PyTorch execution path. The optional download command verifies each safetensors shard and the associated configuration, tokenizer and processor artifacts against its lock. The references use BF16 and the PyTorch SDPA attention implementation. Stage 2B uses the AMD-published PyTorch and torchvision wheels. It adds no separate CUDA, quantization or serving backend. [2B model card](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) · [4B model card](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) · [Transformers processor and model](https://huggingface.co/docs/transformers/model_doc/qwen3_vl)

## Input modes

The default supplies an ordered series of JPEG images with frame IDs and times in the text. Native video mode passes the already sampled sequence with explicit timestamp indexes on a microsecond clock. Video resampling is disabled. Both modes use capped edges and the same source presentation times. Each output can cite only the supplied frame IDs. The validated result separately stores source PTS and time base for each citation.

The 2B checkpoint was established first on the RX 9070 XT. The comparison keeps model choice explicit because weight size, memory use and title-level accuracy affect suitability.

## 2B observations

On the regression sample, 2B correctly described the motion of hands toward each other and could reject routine gym sequences and podcast imagery. It also classified two sustained hand gestures as cinematic under the fixed pool. A contextual window included the start of the annotated basketball play, but the response stopped at game preparation. The small shortlist missed several *Sol Levante* events, and the model assigned no correctly matched aura or action picks at 10%. It could describe visible changes in the anime's lighting and character reveal but echoed prompt text and cited only early effects in one example. The fresh shorts exposed this issue more often and returned no time matches. [Accuracy details](stage-2b-accuracy.md)

An initial custom query for a dramatic sunrise or burst of golden light in *Sol Levante* reviewed four windows that missed the annotated sunrise. 2B validated three replies and 4B validated four. Neither returned a custom clip. This probe mixes a candidate-coverage failure with general cinematic classifications and cannot establish sensitivity to the annotated sunrise.

A controlled follow-up reviewed the 157.458–165.458 s window containing the actual sunrise and two bright distractors at 111–119 s and 134.5–142.5 s. With the separate version 3 custom prompt, both models correctly rejected the distractors as ordinary and returned no clip. The positive window failed schema validation twice for each model. 2B produced an unsupported category, and 4B omitted required fields. This is a custom-retrieval failure even with confirmed candidate coverage. The automatic evaluation used prompt version 2 throughout.

## Same-window 4B comparison

Both checkpoints ran natively in BF16 on the RX 9070 XT. The regression comparison used the same four broad candidate windows per title, with six ordered images per window. At 10% the broad hybrids each matched 2/12 by time and 2/5 quiet. The 4B hybrid labeled both matched emotional events correctly. The 2B hybrid labeled one correctly. With refinement both matched 1/12 and 1/5 quiet. The 4B refined result had one false positive, versus two for 2B. Both models missed the action and aura annotations under this shortlist.

| Regression comparison | 2B | 4B |
|---|---:|---:|
| Valid after up to two attempts | 17/20 | 16/20 |
| Accepted responses that copied the example event field | 4/17 | 12/16 |
| Median generation attempt, processor through last token | 1.70 s | 2.11 s |
| Checkpoint verification and model setup | 6.0–7.3 s | 10.7–11.1 s |
| Peak process RAM | 4.68 GiB | 8.98 GiB |
| Peak HIP allocator allocated / reserved | 4.20 / 4.27 GiB | 8.63 / 8.71 GiB |

The 2B runs reused 13 previously validated answers. The 4B runs generated all answers and reused frame extraction. Total wall times were 17.7–24.9 s per title for 2B and 28.9–37.1 s for 4B. Model setup and per-attempt timings provide closer comparisons than those wall times.

4B described several changes clearly, including hands moving together and a person leaving a station frame. Its event field often copied “visible event” from the format example, including some replies with a meaningful change field. A valid schema therefore overstates usable description quality. 4B rejected the four podcast windows as ordinary and produced descriptive evidence for some hand gestures. The basketball sequences frequently received example text.

The eight-window fresh comparison used identical candidate plans across models. 4B found one of six events at 10%, a correctly categorized emotional event. 2B found zero. The 4B workers took 42.9 and 49.3 s on the two films with cached image bundles and no cached reasoning. Eleven of 16 responses validated. The 2B checkpoint remains the default for optional contextual analysis with about half the memory use. The measured 4B gain amounts to one additional fresh match and no additional 10% regression matches.

Reproduce the regression comparison after both explicit model downloads. Use the same visual reports and project for both runs. An explicit shared `--context-cache` reuses extracted frames across models.

```powershell
$comparison = @('--split', 'regression', '--prior-visual', 'runs/stage2a-comparison/run-fc21c6652b4c', '--visual-project', 'runs/stage2a-corpus.sqlite3', '--pool', 'broad', '--candidates', '4')
python stage2b_eval.py run @comparison --model 2b --context-cache runs/model-comparison.sqlite3
python stage2b_eval.py run @comparison --model 4b --context-cache runs/model-comparison.sqlite3
```
