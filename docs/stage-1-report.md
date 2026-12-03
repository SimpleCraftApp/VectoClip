# Stage 1 engine report

Stage 1 adds a local Python worker that streams source video, stores CLIP vectors and multimodal features, and returns structured highlight candidates. The Stage 0 CLI remains available as a baseline. The engine and its project database run on Windows without a server.

## Implementation and evidence

| Requirement | Result |
|---|---|
| Preserve Stage 0 | Verified `a70a9f4` on a clean working tree, initialized private `main` from that commit, and published `stage-0-complete` at the same revision. Stage 0 tests and the real-model baseline run passed. |
| Native AMD and CPU | CPU FP32 and native HIP FP32/FP16 ran real CLIP forwards. GPU output is verified on device and synchronized before copying. An explicit CPU run remains available if HIP fails. |
| Stream long media | Decoded 63,445 frames and kept 1,341 embeddings on a 44-minute AV1 interview and field-test broadcast. VFR, source PTS, audio offset, and truncated-file behavior have integration tests. |
| Recover after interruption | Forced exit after 64 committed samples on the 44-minute run. The resumed run generated only the remaining 1,277 samples and reproduced the full run's candidate list. |
| Reuse analysis | Same-source cache repeat did no visual or audio processing. Offline ranking uses cached frames and text vectors, or computes only new text vectors. |
| Score and validate independently | Visual, visual plus temporal/motion, visual plus audio, and full modes used the same cached inputs. The labeled clips expose both gains and regressions. [Accuracy results](stage-1-accuracy.md) |
| Commercial foundation | Dependency and AMD runtime pins, checksum-verified model download, media provenance and platform setup are documented. [License audit](license-audit.md) |

## Decisions against the original roadmap

Stage 0 proposed comparing SigLIP 2 and OpenCLIP immediately, adding temporal VLM reranking, trying more Windows inference providers and testing export conformance. This brief prioritizes a reliable CLI, a verified HIP path and lightweight temporal evidence. Stage 1 keeps CLIP ViT-B/32 and measures its errors before adding alternatives. Its successful GPU runs, measurable warm throughput and small visual vector make it an appropriate baseline. The accuracy results provide insufficient evidence that it is the best screening model. A qualified SigLIP 2 comparison remains worthwhile on a larger independently labeled corpus.

VideoMAE's fixed-label temporal heads may be useful for selected action classes, while Stage 1 categories require open-vocabulary editorial relevance. The implementation uses temporal consistency, scene duration, subject-motion residual and translation cues with no pretrained temporal runtime. Audio uses energy, onset, silence and spectral-change evidence. A commercial audio classifier such as YAMNet remains an experiment until a selected checkpoint and runtime can improve this sample without adding a disproportionate packaging cost.

The CLI uses a synchronous bounded batch and SQLite BLOBs. These give backpressure and allow a frame batch and its resume data to commit together. A single writer is enough for the current worker. A killed visual job resumes by seeking and replaying to the last committed timestamp. An interrupted audio phase restarts only its streaming pass. JSON results export atomically after persisting the authoritative results.

## Remaining limits

- Editorial relevance is still weak. The best measured ablation found 7 of 11 annotated moments and produced 20 unmatched candidates in the reviewed windows. Fine-polished scene understanding and commercial accuracy remain future work.
- Presentation timestamps remain source-relative with exact PTS metadata. Highlight start/end estimates use configurable windows clamped to shots. Fades, rotation transforms, HDR tonemapping and exact export are future work.
- Resume protects a valid project's committed frames. Byte-level damage to a SQLite file requires a backup or a fresh project. Model and logical frame-cache corruption can be rebuilt.
- HIP memory metrics cover PyTorch's allocator. Total adapter memory and deployment redistribution clearance are pending. The dedicated AMD lock follows the measured package versions. The full AMD reinstall was not repeated in a second environment.

See the [Windows setup](../README.md), [benchmarks](stage-1-benchmarks.md) and [Stage 2 recommendations](roadmap.md).
