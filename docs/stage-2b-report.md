# Stage 2B contextual video intelligence

Stage 2B adds an optional local Qwen3-VL pass after CLIP. The original fast workflow remains available. The contextual worker reads a bounded candidate plan and writes independent checkpoints in a local SQLite database. Candidate planning can include quiet poses, motion peaks, cuts and sparse timeline coverage in addition to CLIP. Final clip budgets are applied after contextual inference.

On the five regression titles at a 10% duration budget, the eight-window 2B broad hybrid with boundary refinement matched 3/12 events and 1/5 quiet events. Stage 2A matched 3/12 and 3/5 respectively. Broad refinement reduced time-based false positives from 14 to zero across three selected clips. One clip also matched its reference category. On the two fresh films, the eight-window 2B pass found 0/6 events, 4B found 1/6 on the same windows, and Stage 2A CLIP found 3/6. Both development targets remain unmet. Contextual reasoning remains optional.

## What Stage 2A missed

All 12 inherited held-out annotations had sampled evidence and at least one CLIP proposal capable of matching at IoU 0.30 before final budgeting. Three made the 10% cut. The nine misses had a feasible matching candidate that ranked below the selected intervals. Five of the nine also lacked a correct-category match anywhere in the pre-budget CLIP list. A 10% duration cap could theoretically fit matching clips for all 12 under perfect boundaries. That bound excludes editorial context and assumes a matching interval can be as short as 30% of its reference event. [Accuracy diagnostics](stage-2b-accuracy.md)

## Contextual output contract

The VLM uses the supplied images or short video context as evidence. It separates visible events and changes from inferred significance and can classify candidates as ordinary or insufficient. It receives frame IDs and original time offsets, and is instructed to treat text in frames as scene content. It has no tools and performs no actions based on its output.

The validator checks response shape, category, ordinal relevance, local frame IDs and interval ordering. It derives timestamps from the supplied frame records rather than trusting generated times. The [reasoning schema](context-reasoning.schema.json) describes validated results. Raw responses, including failed attempts, remain separate. Passing validation establishes structural grounding and does not verify factual accuracy.

## Processing modes

| Mode | Path | Default limits |
|---|---|---|
| Fast | `analyze --quality fast` | Existing CLIP-only path |
| Balanced | `context-plan` and `context-analyze` | Eight candidates, six frames each, 224-pixel edge, four seconds on each side |
| Deep | Both contextual commands with `--profile deep` | Twenty candidates, ten adaptive frames each, 320-pixel edge, six seconds on each side |

The context pipeline supports explicitly selected HIP and CPU, resumable per-candidate validation, checksummed reusable frame bundles and bounded token generation. Cancellation can stop between frames or generated tokens. The stage records failures instead of silently invoking a CPU fallback. Models unload at the end of the contextual run. [Model comparison](stage-2b-model-comparison.md) · [Benchmark results](stage-2b-benchmarks.md)

## Verification and limits

The reference Windows HIP run verified model placement on the RX 9070 XT, a bounded 44-minute source analysis, a process kill and restart, cache reuse, and the insufficient-memory error. All 27 automated tests passed. CPU CLIP completed the original fixture. The contextual CPU, contextual FP16, quantized, and alternative runtime paths have no hardware benchmark in this stage. Unsupported-operator propagation was tested with a simulated provider failure.

The accuracy comparisons use a small corpus with provisional labels and no independent reviewers. The observed citation and description failures keep the contextual pass experimental. Stage 2C remains roadmap work. [Accuracy and evidence audit](stage-2b-accuracy.md) · [Stage 2C roadmap](roadmap.md)
