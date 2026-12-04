# Stage 2C audio-assisted discovery and clip refinement

Stage 2C adds an optional acoustic discovery path, event-aware clip boundaries and a local video review report. Fast CLIP remains the default. Qwen can contribute bounded positive evidence when supplied from a matching run. Ordinary analysis and the local reviewer use neither Qwen nor a new audio model.

## What was implemented

- `analyze --collect-audio` caches the existing half-second acoustic features independently of the visual rank. The analysis stores aligned energy, peak, flux, onset, silence and coverage. Stage 2C derives local transients, rises, texture changes and post-silence cues, and exposes energy modulation for inspection. Scores account for nearby motion and cut cues without requiring either.
- `discover` combines the complete unbudgeted visual list with independent, bounded motion, shot, quiet and optional audio proposals. It exposes tuned settings for discovery sensitivity, category, audio contribution, clip count and absolute or percentage duration. It reports the broad original list separately from editable intervals and automatic output.
- Refinement preserves the event interval and original proposal, applies configurable context and duration bounds, and can align near cuts and onsets or retain a short adjacent continuation. Same-category overlap consolidation is optional. If the modeled event cannot fit the length ceiling, the original remains in the ranked report.
- `review` verifies the source against the analysis and writes one offline HTML file. Reviewers can preview a candidate, set boundaries from playback, correct a category, mark useful or irrelevant clips and missed events, record preferences and notes, and export JSON decisions. There is no media upload.

## What the measured results support

On two newly frozen titles, audio-assisted and temporal CLIP each found 2/6 events at 10% and neither found a quiet event. Audio added one potential match on a prior title that the temporal proposal pool missed. It did not deliver additional recall at that budget. Audio therefore remains optional.

On four paired new-source candidates, mean overlap with provisional editorial intervals increased from .306 to .489 after refinement. One refined clip covered its entire annotated event. At 10%, refined greedy selection found one of six events compared with two for the original intervals. Longer context improves some available edits and can reduce how many fit. Keep the editable list available for reviewers. No independent human review is available. [Accuracy](stage-2c-accuracy.md)

The native RX 9070 XT run reused nine existing visual jobs and analyzed two new sources. The 44-minute recovery test reused visual embeddings, restarted incomplete audio after a forced stop, and reproduced exactly the same audio rows and visual ranking. The Fast CPU path, local browser review and regression suite were also verified. [Benchmarks](stage-2c-benchmarks.md)

The recommended next validation is independent review of audio-supported versus silent clips and of edited intervals. The 85% overall and 75% emotional recall goals remain open. Additional sound-event classification needs labeled evidence that it improves editorial decisions before becoming a dependency.
