# Stage 0 benchmark results

Measured on Windows 11 build 26300 with Ryzen 7 9700X, Radeon RX 9070 XT 16 GB, Python 3.12.10, PyTorch `2.15.0+rocm10.2.0` and reported HIP runtime `7.17.26434`. CPU and HIP used the same installed PyTorch distribution. The reference input contains 16 sampled frames from four original, dialogue-free 3-second scenes. The HD fixture repeats those four scenes three times.

```powershell
python fixture.py runs/sample.mp4
python benchmark.py runs/sample.mp4 runs/sample.annotations.json --output-dir runs/reference
python fixture.py runs/sample-hd.mkv --width 1280 --height 720 --codec libx264 --cycles 3
python stage0.py runs/sample-hd.mkv --repeat 2 --output runs/hd.json
python benchmark.py runs/sample.mp4 runs/sample.annotations.json --timeout 0.1 --output-dir runs/timeout
```

## Measured performance

Cold is the first analysis with cached model files and includes verification, model initialization and first forward. Warm repeats the analysis immediately with the same model instance. OS file caches were uncontrolled, and concurrent local work overlapped some runs. Treat this as a feasibility check. The benchmark records external process wall time separately, including interpreter startup and report writing.

| Input and backend | Cold total | Warm total | Video seconds per wall second, cold / warm | Peak process RAM | Peak GPU allocated / reserved |
|---|---:|---:|---:|---:|---:|
| 12 s, 320×180 MPEG-4, CPU FP32 | 49.019 s | 12.681 s | 0.245 / 0.946 | 1,096 MiB | — |
| Same input, HIP FP32 | 17.912 s | 0.130 s | 0.670 / 92.456 | 1,938 MiB | 665 / 714 MiB |
| Same input, HIP FP16 | 16.173 s | 0.121 s | 0.742 / 99.055 | 2,201 MiB | 381 / 400 MiB |
| 36 s, 1280×720 H.264, CPU FP32 | 49.474 s | 62.187 s | 0.728 / 0.579 | 1,100 MiB | — |

The RAM value is the process working-set high-water mark through the warm run. GPU values are device allocator high-water marks. Driver allocations and total adapter usage remain to be measured. The GPU timing gap between cold and warm makes single-pass comparisons particularly sensitive to initialization.

| Input and backend | Decode cold / warm | Image preprocessing cold / warm | Inference cold / warm |
|---|---:|---:|---:|
| 12 s, CPU FP32 | 0.009 / 0.006 s | 0.051 / 0.014 s | 26.835 / 12.565 s |
| 12 s, HIP FP32 | 0.005 / 0.005 s | 0.012 / 0.006 s | 12.938 / 0.038 s |
| 12 s, HIP FP16 | 0.005 / 0.005 s | 0.011 / 0.008 s | 10.890 / 0.026 s |
| 36 s, CPU FP32 | 0.076 / 0.115 s | 0.044 / 0.518 s | 35.708 / 58.899 s |

Both HIP runs verified device-resident features, synchronized and copied back finite model outputs. Both precisions failed with `hipErrorInvalidKernelFile` in the restricted process. A device matrix multiply and both real CLIP configurations succeeded outside that restriction. CUDA and other GPU runtimes were researched only. Quantized CLIP was deferred until a Windows runtime supports an appropriate exported graph and a comparable precision test.

## Measured ranking

All three reference paths gave temporal recall@5 and AP@5 of 1.00 on three annotated events at IoU ≥ 0.30. Candidate matching is time-based and category-agnostic. The ranked timestamps and prompts were identical in all three paths. The largest absolute relevance difference from CPU on the warm candidates was 0.000000194 for HIP FP32 and 0.000132 for HIP FP16. The isolated Windows setup also produced 16 samples and four candidates with the PyTorch 2.9.1 CPU wheel. These are the warm CPU candidates from the comparative benchmark.

| Rank | Time range | Best prompt category | Relevance |
|---|---|---|---:|
| 1 | 4.25–6.00 s | Action | 0.086543 |
| 2 | 6.00–8.25 s | Quiet emotion | 0.074745 |
| 3 | 9.00–10.50 s | Cinematic | 0.047388 |
| 4 | 0.00–1.50 s | Quiet emotion | −0.026147 |

The fourth-ranked interval is the ordinary scene and its negative relevance shows stronger affinity to the ordinary-room prompt. This small constructed example gives no estimate of genre-wide recall or false-positive rate.

## Failure and recovery

The restricted GPU attempts produced failed run records and the separate CPU run completed. A forced 0.1-second timeout terminated each worker and preserved a summary with three explicit timeout records. Unit tests verify cancellation status, invalid-media failure and that a failed JSON write leaves the previous report intact. The CLI can be rerun after failure. Durable in-job checkpoints, adapter-level VRAM, a broad annotated corpus and hour-scale media validation remain Stage 1 work.
