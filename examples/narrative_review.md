# Narrative review — synthetic example only

This record illustrates the review format for the bundled synthetic case. It is not a formal test answer and its scientific wording must not be reused for another case.

- Goal and audience: review the evidence and boundaries for listeners concerned with controls, numerical consistency, and limitations; 480 seconds across seven main pages, with one zero-time appendix.
- Problem: source.md line 5 asks whether lightweight scheduling can reduce waiting time without changing user priorities.
- Mechanism: source.md lines 9 and 13 describe deterministic aging while retaining administrator-defined priority classes.
- Primary result and control: source.md line 15 reports 120 to 84 seconds; line 19 reports 119 seconds with aging disabled; line 17 bounds the 30% relative change to the supplied example.
- Limitations: source.md lines 23 and 25 restrict the workload and hardware interpretation.
- Follow-up and conclusion: source.md line 31 requires real-log repeated comparisons and variability reporting; line 29 states a testable mechanism rather than production effectiveness.
- QA focus: named control, absolute/relative consistency, workload and hardware boundaries, ablation evidence, reproducibility details, generalizability, alternative interpretation, and evidence strength.
- Tradeoffs: keep the protocol and reproducibility record in the appendix if they do not fit the main time budget; do not displace the primary result/control with generic background.
- Visuals: no registered scientific figure supports these pages; retain `visual.type=none` rather than inventing a graphic.
