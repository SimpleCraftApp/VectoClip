# Stage 2B.1 accuracy recovery

Stage 2B.1 keeps Fast CLIP as the production path. The optional adaptive plan separates the full visual candidate pool from the smaller set sent for local Qwen review. The default experimental ranking uses contextual evidence as a bounded bonus. Original visual proposals stay eligible when a reply is missing, invalid, ordinary or insufficient.

The fixed-shortlist replay exposed two independent failures. Qwen rejected pre-budget matches for two basketball plays and failed to validate a quiet match in *Hands*. The eight-window broad plan also had limited coverage before Qwen ran. Comparing false positives by reviewed time alone obscured a second difference. At the nominal 10% budget, the earlier refined output used 14.0 seconds of the 53.3-second allowance. CLIP used 52.0 seconds. [Accuracy analysis](stage-2b1-accuracy.md)

## Pipeline changes

- The adaptive planner starts with high-ranked CLIP proposals, uses category-specific evidence for action and quiet scenes, adds motion peaks, shot transitions and timeline coverage, and deduplicates nearby contexts. Scene count and duration determine a cap within the requested maximum. Review order has a stable prefix when the maximum increases. Action gets shorter contexts and sustained quiet and cinematic proposals get wider contexts.
- Two compact prompt orders use the same six fields. A single list of cited frame IDs replaces model-generated relevance and interval fields. Validation derives the ordinal score and intervals and keeps the existing public output schema. It still validates frame IDs, order and the response shape. Prompt and frame cache identities remain independent.
- `boost` adds positive evidence only. `bounded` uses a smaller bonus when model and visual categories agree and a still smaller bonus when they disagree. Both preserve the visual category. `guarded` also tests local boundary changes and retains the original interval. The old VLM-only and hybrid modes remain available for controlled comparison.
- The diversity selector evaluates a limited number of feasible combinations using relevance, distinct categories and used time, then fills available time from the remaining ranks. It operates on complete candidate intervals. `context-select` runs it on the visual plan without Qwen. The contextual CLI defaults to greedy selection.
- Custom retrieval can use Qwen evidence and fallback proposals from a CLIP report generated for the same query. An automatic visual plan provides no automatic-category fallback for unrelated custom requests.

The original Qwen releases and native HIP implementation provide the runtime. Stage 2B.1 adds no model download, runtime or package dependency. [Windows benchmarks](stage-2b1-benchmarks.md)

## What the results support

At a 10% allowance the new greedy bounded rank returned the same 3/12 overall and 3/5 quiet as CLIP on the Stage 2A titles. It lost one of the three CLIP matches on the Stage 2B titles. On the Stage 2A titles the diversity selector recovered 6/12 with nine false positives, compared with 3/12 and 14 for greedy CLIP, at 52.65 and 52.02 selected seconds respectively. CLIP alone achieved the same result under diversity selection. At 5% the diversity result on this split regressed.

All variants found 0/7 at 10% on the two frozen new films. Neither 85% overall nor 75% quiet recall was reached. The labels have no independent review, and the spot check found unresolved factual and citation issues despite improved structured output. Keep Qwen as an experimental review option. The measured alternative direction is to improve early CLIP proposal coverage on new titles and test the CLIP-only diversity selector on additional independently annotated sources. [Accuracy and limitations](stage-2b1-accuracy.md)

The native 2B corpus run validated 71/71 contexts and reproduced all rankings from cache. The 44-minute regression test recovered the same rankings after forced interruption. The custom sunrise test returned the correct event through its query-specific CLIP fallback. Both model replies assigned it to `ordinary`. All 31 automated tests and the Fast CPU fixture passed. The explicit contextual CPU path has no new performance measurement in this stage. [Windows benchmarks](stage-2b1-benchmarks.md)
