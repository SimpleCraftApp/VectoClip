# Stage 1 benchmarks

Measurements used Windows 11 build 26300, Python 3.12.10, Ryzen 7 9700X and Radeon RX 9070 XT 16 GB with driver `32.0.32015.16001`. The comparable CPU/HIP sweep used six CPU threads with PyTorch `2.15.0+rocm10.2.0`, Transformers 5.23.0 and the torchvision image processor. HIP reported runtime `7.17.26434`. The standalone PyTorch 2.9.1 CPU wheel was verified separately; its timings are excluded from the comparable sweep.

A cold run starts a new process and empty project with an already downloaded model. A warm run starts a new process and reuses verified frame, audio and prompt caches. Outer wall time includes process startup and result publication. Both use ordinarily cached OS I/O. Single-trial values, including HIP initialization, can vary substantially with host load. RAM is process peak working set. VRAM is peak PyTorch allocated/reserved memory on the device and excludes driver and other adapter allocations.

## Native Windows CPU/HIP sweep

The 59.56-second, 640×480 Theora *0 A.D.* clip decoded 1,489 frames per run. The balanced profile uses batch 8, 1.0-second nominal cadence and 384-pixel analysis edge. The small-batch profile changes batch to 2. Dense changes cadence to 0.5 seconds and smaller-image changes edge to 224. Scene and motion sampling may shorten gaps.

| Backend | Profile | Samples | Cold wall s | Warm wall s | RAM MiB | VRAM MiB allocated/reserved |
|---|---|---:|---:|---:|---:|---:|
| CPU FP32 | Balanced | 60 | 28.146 | 0.263 | 1,098 | — |
| CPU FP32 | Small batch | 60 | 62.272 | 0.260 | 1,091 | — |
| CPU FP32 | Dense | 115 | 43.514 | 0.275 | 1,098 | — |
| CPU FP32 | Smaller image | 60 | 27.154 | 0.270 | 1,092 | — |
| HIP FP32 | Balanced | 60 | 13.146 | 0.247 | 1,874 | 677/790 |
| HIP FP32 | Small batch | 60 | 13.201 | 0.267 | 1,861 | 662/712 |
| HIP FP32 | Dense | 115 | 13.137 | 0.287 | 1,873 | 677/790 |
| HIP FP32 | Smaller image | 60 | 13.111 | 0.253 | 1,870 | 677/790 |
| HIP FP16 | Balanced | 60 | 13.076 | 0.261 | 2,120 | 384/402 |
| HIP FP16 | Small batch | 60 | 13.517 | 0.270 | 2,132 | 378/400 |
| HIP FP16 | Dense | 115 | 13.129 | 0.259 | 2,139 | 384/402 |
| HIP FP16 | Smaller image | 60 | 13.111 | 0.269 | 2,136 | 384/402 |

Balanced CPU FP32 spent 1.20 seconds decoding, 0.15 seconds sampling, 0.04 seconds preprocessing and 20.13 seconds on image encoding including transfer and synchronization where applicable. HIP FP32 spent 1.15, 0.12, 0.03 and 6.13 seconds respectively. Per-minute wall time is close to these wall totals because the clip is just under a minute. Increasing batch size helped CPU in this sweep. GPU process startup and first forward dominated the short clip. Smaller analysis images reduce RGB buffers and intermediate host copies before the fixed CLIP input size. The encoded frame dimensions and CLIP patch grid stay fixed.

CPU FP32, HIP FP32 and HIP FP16 returned the same 12 ranked intervals and categories for the balanced profile. The largest absolute relevance differences from CPU were 0.00000017 in HIP FP32 and 0.000127 in HIP FP16. Reducing the FP16 image edge to 224 produced nine candidates, so input-size changes should be evaluated on accuracy as well as runtime.

## Long-form recovery

The NASA run processed 2,643.541 seconds (44:03.541) of 854×480 AV1/Opus. The HIP FP16 profile used batch 16, a nominal 2-second cadence and 256-pixel analysis edge. It completed with 63,445 decoded frames, 1,341 embeddings, 5,288 audio windows and zero reported corrupt packets or invalid presentation timestamps.

| Run | Wall time | Seconds per video minute | Peak RAM | Peak HIP allocated/reserved | New image embeddings |
|---|---:|---:|---:|---:|---:|
| Cold | 36.916 s | 0.838 | 2,108 MiB | 392/404 MiB | 1,341 |
| Warm | 0.348 s | 0.0079 | 49 MiB | No inference | 0 |
| Forced stop after commit | 12.587 s | — | — | — | 64 committed |
| Resumed | 35.644 s | 0.809 | 2,106 MiB | 392/404 MiB | 1,277 |

Cold time included 10.10 seconds of packet decode, 7.70 seconds of sampling and scaling, 0.54 seconds of preprocessing, 7.19 seconds of image inference/transfer and 5.01 seconds for audio. Other wall time includes model setup, text encoding, checksumming and SQLite work. A development run that created a new scaler per frame recorded 37.35 seconds of sampling; the measurements had different contention. The reusable scaler removed repeated scaler construction and the final run measured 7.70 seconds in that phase.

The worker was killed without cleanup after the 64-sample progress record, producing no published result. Resume reused those 64 embeddings, sought and replayed decoder state, and produced the same 1,341-sample total and identical structured candidates as the clean run. A Windows Ctrl+Break test on the real CPU CLI exited 130, recorded a canceled job with four saved embeddings and preserved the previous report. Unit/integration tests separately exercise logical corruption, changed sources, changed settings and cancellation.

## Warm HIP transport profile

Each batch used two warm-up calls then 12 measured forwards on in-memory generated frames. The profiler deliberately synchronizes at each boundary to isolate host-visible durations. These measurements include synchronization costs and describe an instrumented execution path.

| HIP precision | Batch | Preprocess ms | Upload + sync ms | Forward + sync ms | Readback + sync ms |
|---|---:|---:|---:|---:|---:|
| FP16 | 2 | 0.822 | 0.295 | 3.649 | 0.128 |
| FP16 | 8 | 2.498 | 0.422 | 5.071 | 0.166 |
| FP16 | 16 | 5.364 | 1.076 | 8.002 | 0.183 |
| FP32 | 2 | 0.811 | 0.299 | 6.432 | 0.153 |
| FP32 | 8 | 3.129 | 0.698 | 15.559 | 0.209 |
| FP32 | 16 | 8.085 | 1.075 | 23.720 | 0.333 |

Batch 16 amortizes warm forward time across more frames and requires higher peak allocation. The contiguous bounded batches transfer a single tensor per forward, and only normalized vectors return from the device. The profiler found synchronized round trips smaller than preprocessing and the forward at these batch sizes. Transfers remain a candidate for improvement on a larger or high-resolution encoder; profile before adding pinned staging buffers or extra concurrent queues.

## Reproduction

```powershell
python stage1_benchmark.py runs/corpus/gameplay.ogv --profile balanced --profile small-batch --profile dense --profile smaller-image
python stage1_benchmark.py runs/corpus/nasa.webm --device hip16 --profile long --recover-after 64
python stage1_profile.py --precision fp16 --output runs/hip-profile-fp16.json
python stage1_profile.py --precision fp32 --output runs/hip-profile-fp32.json
python -m unittest discover -v
```

Each benchmark directory contains its command logs, output JSON and summary. Failed devices and timeouts have distinct statuses. Explicit HIP never silently retries on CPU. Additional Windows inference runtimes were not introduced. [Corpus and ablation protocol](stage-1-accuracy.md)
