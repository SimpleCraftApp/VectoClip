# Roadmap

## Stage 1 outcome

The CLI now streams and checkpoints visual analysis, stores reusable embeddings, supports four scoring ablations, and runs on CPU and native HIP. The longer video and interruption gates were verified on reference hardware. Lightweight temporal evidence improved precision on the small corpus, while recall stayed at 7 of 11. Audio changed the ranking without increasing recall. [Stage 1 report](stage-1-report.md) · [Accuracy details](stage-1-accuracy.md)

## Stage 2A outcome

Stage 2A compared CLIP and SigLIP 2 on matching timestamps, added the time-budget protocol and evaluated new held-out titles. CLIP remains the default encoder. The context ranker is available alongside the Stage 1 comparison, with audio off by default. [Stage 2A report](stage-2a-report.md) · [Evaluation](stage-2a-accuracy.md)

## Stage 2B.1 outcome

The experimental pipeline separates visual eligibility from contextual review and keeps CLIP available when Qwen evidence fails. CLIP diversity selection doubled recall from 3/12 to 6/12 on the Stage 2A regression titles at essentially the same output duration. It found no fresh events at 10%, and the 5% regression result fell. Prioritize later evaluation of proposal coverage on new titles and of CLIP-only time allocation before increasing VLM cost. [Stage 2B.1 report](stage-2b1-report.md) · [Accuracy](stage-2b1-accuracy.md)

## Stage 2C priorities

Stage 2B adds optional local contextual reviews with validated citations, hybrid rankings and a reusable inference cache. The measured candidate ceiling varies sharply with shortlist size. The original fast CLIP workflow remains available. [Stage 2B report](stage-2b-report.md) · [Candidate ceilings and accuracy](stage-2b-accuracy.md)

1. Obtain independent editorial annotations and measure agreement on multi-shot reactions, short sports plays, gameplay and intentionally ordinary scenes. Freeze a new title-level test split before tuning.
2. Raise short-action and narrative-transition coverage per reviewed window. Track one-to-one candidate coverage, factual grounding and accepted abstentions across shortlist costs. Address copied example text and examine wrongly categorized anime action, entrances and quiet reactions using timestamped examples.
3. Compare visual context and audio-added ranking on identical windows and candidate budgets. Look for a repeatable gain on held-out titles and retain silent footage and ordinary-scene controls. Keep audio explicit and optional until measured gains justify a default.
4. Assess category scores and clip refinement independently. Validate exact trim and export, rotation, color, HDR and audio sync before desktop work. Keep additional models optional and qualify AMD redistribution terms separately.

The development targets remain 85% overall and 75% quiet/emotional recall at a 10% duration budget. Treat reviewed-window performance as a small-corpus diagnosis.
