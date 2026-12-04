# Stage 2B.1 Windows benchmarks

The reference machine is a Ryzen 7 9700X with an AMD Radeon RX 9070 XT 16 GB on Windows 11. The native worker uses the existing AMD PyTorch `2.15.0+rocm10.2.0`, HIP `7.17.26434`, Transformers `5.23.0` and BF16 configuration. We reused the pinned Qwen3-VL 2B revision `89644892e4d85e24eaac8bacfd4f463576704203`. The targeted larger comparison uses the previously installed 4B revision `ebb281ec70b05090aa6165b016eac8ec08e71b17`. [Checkpoint verification records](stage-2b-model-comparison.md)

## Targeted prompt timings

The same eight basketball contexts reused extracted JPEGs. Each timing includes model verification and setup, followed by generation and bounded retries. It excludes the earlier CLIP analysis.

| 2B prompt | Accepted replies | Worker inference time |
|---|---:|---:|
| Stage 2B legacy | 8/8 | 31.4 s |
| Expanded classification-first | 1/8 | 60.0 s |
| Expanded observation-first | 0/8 | 52.9 s |
| Compact classification-first | 8/8 | 25.9 s |
| Compact observation-first | 8/8 | 23.6 s |

The historical legacy entry extracted fresh frames. The table uses the reported inference field across all five runs. Cache and model initialization differences limit the precision of speed comparisons. Classification-first and observation-first compact runs both generated eight attempts.

## Corpus timing and observed review cost

The compact classification-first workers reviewed 71 contexts across nine titles. All 71 validated. Two compatible answers were already cached from the targeted run, and the remaining 69 each took one attempt. Worker wall time was 24.5–29.6 s per title. Model verification and setup took 5.87–6.15 s. Peak RAM was 4.67 GiB, with 4.18 GiB allocated and 4.27 GiB reserved by HIP. Every warm worker reused all its answers, skipped model setup and reproduced identical rankings in 0.28–0.40 s.

Across the same frozen plan prefixes, the first four reviews per title totaled 36 contexts and 103.51 s of actual processor, transfer and generation time. The complete eight-window cap totaled 71 contexts and 145.65 s. These measurements exclude frame extraction and loading and charge native first-use kernels to the first generated response. The two cached answers incurred no generation time. Stopping at four windows would have saved the measured 42.14 s for the rest of the prefix on these nine titles, while reducing theoretical context coverage from 12 to 8 events across the three splits. The final selector recovered more prior events from the full CLIP pool without further inference.

## Long-video recovery and targeted 4B

The adaptive long plan reused the existing 44:03.541 NASA visual analysis and reviewed four contexts. Cold wall time was 24.97 s with four valid attempts. Frame extraction took 0.42 s and checkpoint verification and setup took 7.12 s. Warm wall time was 0.37 s with all four frame bundles and answers reused, no model setup and identical rankings. The process kill occurred after one durable answer. Restart reused it, generated the other three answers and reproduced the cold ranking in 20.75 s. The configured 256 MiB ceiling returned the explicit insufficient-memory error.

On the cold long run, peak HIP allocation was 4.18 GiB. The largest sampled dedicated Windows GPU usage was 6.76 GiB for the adapter and 4.72 GiB for the process. The adapter sample includes other processes.

The native 12-second fixture validated two windows in 18.17 s cold and reproduced the rankings in 0.31 s warm. Fast CLIP also completed the fixture through the CPU CLI. The 31-test suite covers bounded review, citation validation, selection limits, visual and custom fallback, and the inherited recovery checks.

On the four-window custom comparison, 2B took 19.72 s inside the worker and validated 4/4. 4B took 33.82 s and validated 1/4. Their peaks were 4.17 and 8.59 GiB allocated on HIP. Both used the same candidate plan. The 4B comparison reused extracted frames. [Custom retrieval accuracy](stage-2b1-accuracy.md#custom-search)

## Reproduce

Use the Windows setup and explicitly installed checkpoints from the README. Acquire the frozen evaluation assets using the validation manifest. The runner can reuse the named Stage 2A and 2B report folders and matching SQLite files. Omit those references to rebuild the visual reports when archived results are unavailable.

```powershell
python stage2b1_eval.py run --split all --stage2a-runs runs/stage2a-comparison/run-fc21c6652b4c --stage2b-runs runs/stage2b-fresh/run-7024aad299 --stage2b-regression runs/stage2b-regression/run-141a8806a8 --context-cache runs/stage2b-regression.sqlite3 --warm
python stage2b1_eval.py summarize $summaryPath
python stage2b1_eval.py replay $summaryPath --output runs/stage2b1-replay.json
python -m vectoclip --project runs/nasa.sqlite3 context-plan runs/nasa-visual.json --max-candidates 4 --output runs/stage2b1-long-plan.json
python stage2b_benchmark.py runs/stage2b1-long-plan.json runs/corpus/nasa.webm --prompt-style direct --ranking bounded --recovery --adapter-memory
```

Use `--plan-only` for profile recall ceilings without Qwen inference. Use an empty contextual cache to measure model startup and newly generated evidence. The runner emits actual review count, validation status, time use, allocator peaks and cache hits. A warm run with invalid prior responses can retry them, so its results may include native inference.
