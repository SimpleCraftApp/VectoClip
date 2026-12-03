# Stage 2A benchmarks

Measured on 64-bit Windows with Ryzen 7 9700X, RX 9070 XT 16 GB, Python 3.12.10, PyTorch `2.15.0+rocm10.2.0` and reported native HIP runtime `7.17.26434`. The benchmark hashes each model's ordered offsets, original PTS and time bases read from the project database. Frame keys matched for all nine compared titles, 4,035 samples per model with nominal 1-second cadence, 384-pixel analysis edge and batch 8. Each model used its own image and prompt processor.

## Encoder costs

Cold is a fresh visual-cache job with locally available weights, including hashing, decode, preprocessing, inference, text inference and ranking. Warm reuses the visual and text caches without loading weights. Wall time includes child startup. These are single trials per title, with some concurrent host work. RAM is process high-water. VRAM is PyTorch allocator reservation, excluding driver memory.

| Model, HIP FP16 | Checkpoint snapshot | Total cold wall | Cold end-to-end embeddings/s | Image inference/transfer | Median warm wall | Peak RAM | Peak device reservation |
|---|---:|---:|---:|---:|---:|---:|---:|
| OpenAI CLIP ViT-B/32 | ~606 MB | 194.35 s | 20.8 | 68.03 s | 0.304 s | 2,143 MiB | 402 MiB |
| Google SigLIP 2 Base 224 | ~1.540 GB | 222.49 s | 18.1 | 73.27 s | 0.360 s | 2,675 MiB | 920 MiB |

Each warm comparison returned identical candidates and generated no new visual samples. On the 59.56-second gameplay input, CLIP cold trials measured 13.427 and 13.117 seconds, and SigLIP 2 measured 15.647 and 14.399 seconds. The second trial measured 3.07/4.48 seconds of model setup (CLIP/SigLIP 2), 9.6/10.2 ms of visual checkpoint serialization and writes, and 0.65/0.77 ms for durable result writes. Model setup includes local weight integrity verification. Ranking with cached vectors took 9.1/10.1 ms on that input. SQLite timing excludes final JSON export.

## Native correctness and transport

All 12 probe frames kept the same highest-ranked prompt from HIP FP32 to FP16 for both models. Maximum cosine deviations were 0.000111 for CLIP and 0.000141 for SigLIP 2, below the 0.004 test tolerance. For SigLIP 2, the native forward logits reproduced cached cosine after removing its learned scale and bias, with maximum FP16 discrepancy 0.000144. Production ranking uses normalized cosine margins, not cross-model probabilities. The separate CPU wheel also produced real embeddings and results for both pinned models.

With batch 8 and 12 warm repeats, SigLIP 2 FP16 median times were 4.657 ms for preprocessing, 0.619 ms for upload plus synchronization, 11.857 ms for forward plus synchronization, and 0.242 ms for readback plus synchronization. The probe synchronizes separately at each boundary, which adds synchronization overhead. Refer to the [Stage 1 hardware profile](stage-1-benchmarks.md) for the same approach on CLIP. Transformers and MIOpen emitted advisory warnings on this installation. The tests still checked device-resident features, synchronization, finite outputs and native-logit parity.

## Sampling trade-off on a development title

CLIP HIP FP16 on *Tanuki Musume Ponko*, with the same image edge and batch size:

| Sampling | Samples | Cold wall | 5% recall | 10% recall | 20% recall | 10% false positives |
|---|---:|---:|---:|---:|---:|---:|
| Balanced, nominal 1.0 s | 190 | 18.04 s | 1/4 | 2/4 | 3/4 | 3 |
| Denser nominal 0.5 s | 348 | 26.31 s | 2/4 | 2/4 | 3/4 | 2 |
| Ambiguity sampling, nominal 1.0 s | 211 | 18.16 s | 1/4 | 2/4 | 3/4 | 2 |

Higher cadence helped at the tightest budget on this development title and added about 83% more embeddings. Neither profile improved 10% recall or quiet recall. The default cadence stays unchanged.

## Long form and recovery

CLIP HIP FP16 processed the same 2,643.541-second 480p AV1 NASA input used in Stage 1. It produced 1,341 embeddings from 63,445 decoded frames and used 2,115 MiB peak process RAM. Stage 2A measured 35.234 seconds cold and 0.383 seconds warm. Cold included 10.954 seconds of decode, 8.588 seconds of sampling, 0.599 seconds of preprocessing and 7.916 seconds of image inference/transfer. Ranking took 0.329 seconds cold, including text encoding, and 0.070 seconds warm. Stage 1's 36.916-second cold baseline included audio extraction. The measurements use different audio policy and host conditions.

For the 60-sample gameplay job, a separate run was killed after eight committed samples. Resume processed 52 new samples and matched the clean candidate list exactly. The warm repeat generated zero image embeddings. The unit suite also checks preservation of Stage 1 checkpoint/config keys, cancellation, offline reranking and checksum recovery.

## Reproduction

```powershell
python stage2a_model_probe.py --model clip --output runs/stage2a-clip-precision.json
python stage2a_model_probe.py --model siglip2 --output runs/stage2a-siglip-precision.json
python stage1_profile.py --model siglip2 --precision fp16 --output runs/stage2a-siglip-profile.json
python stage2a_eval.py run --source gameplay --warm --compare-visual
python stage2a_eval.py run --split development --source ponko --model clip --interval 0.5
python stage2a_eval.py run --split development --source ponko --model clip --sampling-policy ambiguity
python stage1_benchmark.py runs/corpus/gameplay.ogv --device hip16 --retrieval context --mode temporal --recover-after 8
python stage1_benchmark.py runs/corpus/nasa.webm --device hip16 --profile long --retrieval context --mode temporal --threshold 0.012
```

The encoder experiment adds no GPU runtime. CLIP remains the default on accuracy, memory and download cost. [Accuracy report](stage-2a-accuracy.md)
