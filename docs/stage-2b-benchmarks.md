# Stage 2B Windows benchmarks

## Measurement setup

The reference is a Ryzen 7 9700X with an AMD Radeon RX 9070 XT 16 GB on Windows 11 x64. The contextual tests use Python 3.12, PyTorch `2.15.0+rocm10.2.0`, HIP `7.17.26434`, Transformers `5.23.0`, and BF16. Device names come from the live provider. The loader checks all model parameters are on the requested device. The default HIP allocator limit is 12,288 MiB.

The drill measures wall clock from worker startup through JSON output, local checkpoint verification and model setup, frame extraction, processor work and transfer, visual prefill through the first generated token, and remaining decode. The GPU measurements distinguish allocator-allocated from allocator-reserved bytes. Windows WDDM performance counters can sample dedicated memory at the adapter and process level. These are periodic samples and device totals include other processes. Process RAM reports peak working set. File-system caches are controlled separately from the SQLite and extracted-frame caches.

## Regression corpus timings

Ten contextual workers reviewed the five regression titles with fixed and broad pools. In comparable fixed runs with eight windows and an empty reasoning cache, wall time was 37.2–43.5 s per title. Broad runs took 23.7–38.5 s and reused one to five earlier answers per title. Checkpoint verification and model setup took 6.1–6.9 s. Extraction plus frame checksum validation took 0.4–7.2 s after rounding. Across 90 distinct context attempts, median preprocessing and upload were 5.5 ms and 1.8 ms, median prefill through first token was 98 ms, and median remaining decode was 1.63 s at 123 generated tokens. The first prefill peaked at 8.21 s, including first-use runtime work. Peak observed RAM, HIP allocated and HIP reserved were 4.67, 4.20 and 4.27 GiB respectively.

Warm workers with every answer available took 0.30–0.40 s and skipped model setup. Workers with previously invalid replies took 19.6–29.6 s as they retried those windows. The rankings were identical on all ten repeats. The regression has 64 distinct input contexts, 38 accepted on the first attempt and 18 more accepted on the retry. Eight were rejected twice. Some invalid contexts recur in both candidate pools.

The inherited CLIP HIP FP16 benchmark also completed on the generated 12-second fixture with 13 visual samples, taking 12.65 s cold and 0.25 s warm. The separate contextual fixture run reviewed two windows, validated both within three attempts and returned identical warm rankings. The original CLIP CPU CLI also completed the same fixture.

## Long source and recovery

The 44:03.541 NASA source produced 1,341 visual samples in the Stage 2A cold HIP run, which took 35.23 s. Stage 2B reused that analysis and evaluated four contexts covering at most 32 seconds of source video. Cold contextual wall time was 34.34 s, comprising 0.38 s of frame extraction and 32.61 s of inference, including 7.08 s of checkpoint verification and model setup. Median generation after the first token was 2.57 s. The four contexts took six attempts and all validated. Peak RAM was 4.68 GiB, with 4.20 GiB allocated and 4.27 GiB reserved by PyTorch on HIP. The separate cold visual and contextual workers took about 69.6 s combined, plus candidate planning. The warm contextual run took 0.59 s, reused four frame bundles and answers, and returned identical rankings without model setup.

A separate cold run of the same four-window plan took 27.46 s with WDDM sampling enabled. At the largest observed dedicated-memory sample on the worker's adapter, the adapter reported 6.22 GiB in use, of which 4.72 GiB was attributed to the inference worker. The sampler refreshes GPU process instances so it can observe allocations made after startup.

Killing the worker after its first validated candidate left one durable answer. Restart reused that answer and reproduced the cold rankings. Restart wall time was 40.83 s on this run, with a new model load and first-use overhead. The 256 MiB ceiling was rejected with an insufficient-VRAM error. Automated tests cover invalid replies, damaged reasoning records, JPEG corruption, cancellation and error propagation for a simulated unsupported operator. Native HIP emitted MIOpen metadata warnings and completed the tested operators. The first long run also rejected a source file from a different NASA title as a hash mismatch.

## Frame count and input modes

The same four *Sol Levante* windows were reviewed with 2B at a 224-pixel edge. The native-video run reused the already extracted six-frame bundles. Decoding timings include startup variations and any retry.

| Input | Wall time | Valid / reviewed | Median input tokens | Peak HIP allocated |
|---|---:|---:|---:|---:|
| Four ordered images | 24.46 s | 4/4 | 677 | 4.16 GiB |
| Six ordered images | 28.03 s | 4/4 | 869 | 4.20 GiB |
| Six native-video frames | 28.14 s | 2/4 | 493 | 4.14 GiB |
| Ten adaptive ordered images | 29.47 s | 3/4 | 1,247 | 4.27 GiB |

The six-image configuration remains the Balanced default. This sample supports its schema validity and cost, with more temporal evidence than four frames. Image-versus-video quality needs a larger comparison. The ten-frame timing isolates sampling density at 224 pixels. The Deep profile defaults to 320 pixels.

## Reproduce

Use a full-source visual analysis to create the long plan. The example uses the 44-minute NASA video pinned as `nasa.webm` in the original corpus manifest. The VLM receives four bounded contexts. [Source manifest](../validation/sources.json)

```powershell
python -m vectoclip --project runs/nasa.sqlite3 analyze runs/corpus/nasa.webm --backend hip --precision fp16 --retrieval context --mode temporal --quality fast --interval 2 --batch 16 --top 500 --output runs/nasa-visual.json
python -m vectoclip --project runs/nasa.sqlite3 context-plan runs/nasa-visual.json --max-candidates 4 --output runs/nasa-plan.json
python stage2b_benchmark.py runs/nasa-plan.json runs/corpus/nasa.webm --recovery --adapter-memory
```

`--modes` also runs four images, six-frame native video and ten adaptive images with the same candidate plan. `--model 4b` repeats the benchmark after download. The recovery test kills the worker immediately after a validated candidate is committed, then verifies the resumed rankings equal the clean result and that the restart reused a checkpoint. It also checks the configured 256 MiB allocator ceiling is rejected on HIP.
