# Roadmap

## Stage 5 outcome

The Windows editor now has a compact discovery panel, a larger source monitor, a full-width timeline, and a dedicated inspector and montage view. Export and project status use the same light and dark design system. Follow-up milestones can use the existing editor and verification harness for broader accessibility, hardware and media testing. [Stage 5 report](stage-5-report.md)

## Stage 4 outcome

The single-source timeline now supports frame navigation, zoom, filmstrip previews, trimming, nondestructive edits and ordered montage. Editorial feedback can be saved locally for independent review. Stage 5 is the dedicated visual design pass. Wider playback testing, editorial studies and commercial redistribution remain separate milestones. [Stage 4 report](stage-4-report.md)

## Stage 1 outcome

The CLI now streams and checkpoints visual analysis, stores reusable embeddings, supports four scoring ablations, and runs on CPU and native HIP. The longer video and interruption gates were verified on reference hardware. Lightweight temporal evidence improved precision on the small corpus, while recall stayed at 7 of 11. Audio changed the ranking without increasing recall. [Stage 1 report](stage-1-report.md) · [Accuracy details](stage-1-accuracy.md)

## Stage 2A outcome

Stage 2A compared CLIP and SigLIP 2 on matching timestamps, added the time-budget protocol and evaluated new held-out titles. CLIP remains the default encoder. The context ranker is available alongside the Stage 1 comparison, with audio off by default. [Stage 2A report](stage-2a-report.md) · [Evaluation](stage-2a-accuracy.md)

## Stage 2B.1 outcome

The experimental pipeline separates visual eligibility from contextual review and keeps CLIP available when Qwen evidence fails. CLIP diversity selection doubled recall from 3/12 to 6/12 on the Stage 2A regression titles at essentially the same output duration. It found no fresh events at 10%, and the 5% regression result fell. Prioritize later evaluation of proposal coverage on new titles and of CLIP-only time allocation before increasing VLM cost. [Stage 2B.1 report](stage-2b1-report.md) · [Accuracy](stage-2b1-accuracy.md)

## Stage 2C outcome

Stage 2C added bounded acoustic discovery, separately editable clip intervals and a local review workflow. Audio increased the proposal ceiling by one event on a prior split. It did not improve delivered recall at the 10% budget. Boundary refinement improved paired coverage of provisional editorial spans and sometimes reduced the number of clips that fit. Audio and Qwen remain optional. [Stage 2C report](stage-2c-report.md) · [Accuracy](stage-2c-accuracy.md)

1. Obtain independent human review of short sports plays, multi-shot reactions and gameplay, with controls for repetitive sound and routine conversation. Record preferred edit ranges and source-level agreement before another detector tuning cycle.
2. Improve candidate coverage in low-detail and long static scenes. Measure whether silent visual and audio-only proposals recover genuinely distinct events. Compare the resulting ranking with uniform and scene controls at comparable output durations.

The development targets remain 85% overall and 75% quiet/emotional recall at a 10% duration budget. Treat reviewed-window performance as a small-corpus diagnosis.

## Stage 2D outcome

The CLI now provides quick stream copy, precise output, selected-clip batches, same-source montages and request-driven previews. AMD AMF encoded H.264, HEVC and AV1 on the reference machine. The verified CPU HEVC path preserves tested HDR10 and HLG metadata. The research binary, production licensing, dynamic HDR and hardware beyond the reference AMD device remain open. [Media compatibility](stage-2d-media-compatibility.md) · [Windows benchmarks](stage-2d-export-benchmarks.md) · [Desktop worker contract](stage-2d-desktop-contract.md)
