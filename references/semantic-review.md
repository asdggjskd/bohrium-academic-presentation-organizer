# Semantic review for an evidence-based academic presentation

Use this checklist after `prepare`, while reading the actual sources and `review_packet.json`. It guides Agent judgment; it is not a completion gate and does not modify the case's original `output_contract`.

## 1. Write the evidence main line first

Write `/app/work/presentation-organizer/narrative_review.md` before editing page prose. Keep it concise and case-specific:

- report goal, audience, net speaking time, and slide-count scope;
- research problem → core mechanism → primary result and named control → limitations → conclusion;
- the exact source, physical page/line, and figure/table label supporting each node;
- content to demote or omit, with the audience/time reason;
- the eight most likely scientific questions and the pages that can answer them.

Do not reuse another case's scientific wording. Read the full surrounding passage in `source_text.json` or the original material whenever the packet is truncated or the claim depends on context.

## 2. Revise the scientific pages

- Select the primary result from the report goal and study design, not from the largest number or longest paragraph. Keep absolute values, relative change, and named control together or adjacent when the material supports them.
- Retain enough problem and mechanism detail to interpret the result. A protocol summary must not displace the mechanism that explains the proposed effect.
- Method, comparison, outcome, limitation, and follow-up must belong to the same study. Valid quotations from different papers do not establish a shared mechanism or ablation chain.
- Give each page one complete, concise claim. A title is a message, not a keyword list or a truncated clause. A bullet adds a comparison, mechanism, numerical detail, or boundary; an empty bullet list is better than repetition.
- Base `evidence_strength` on directness, controls, replication, uncertainty, and source wording. A significance word alone is not strong evidence; a directly stated limitation is not automatically weak evidence for that limitation.
- Distinguish observations, interpretations, and proposed follow-up. Do not invent sample sizes, variance, implementations, outcomes, or timelines.

## 3. Adapt audience and timing

- Use prior knowledge, concerns, and objections to decide what needs explanation and what can be omitted; do not merely replace an audience label or reorder generic headings.
- Preserve exact/max page limits and appendix scope. Keep integer timing, Q&A reserve, and zero appendix seconds consistent with the active route.
- Record important omissions and demotions in `tradeoffs`, including audience/time reasons and evidence locators. Resolve every support/backup ID after reordering.

## 4. Rewrite speaker notes as speech

Across `transition`, `emphasis`, `pause`, and `delivery`, provide a specific scientific link, the key observation or comparison, the evidence boundary, and the implication for this audience.

Notes may repeat a result for emphasis, but all four fields must not consist solely of page wording. Avoid production-only instructions, keyword strings, and repeated boilerplate. Keep actual parameter values distinct from a statement that metadata were recorded.

## 5. Prepare direct answers

- Match each category to compatible evidence: controls require a named comparison or an explicit absence; reproducibility requires protocol/configuration/dataset/seed details or a stated gap; limitations and generalizability require a real boundary.
- Begin with a judgement, then supporting facts and boundaries. A mechanism answer needs distinct method, control, and outcome evidence; one control sentence cannot serve as both the comparison and the outcome.
- Give a concrete alternative interpretation when asked, and label a source conclusion as a conclusion rather than an independent observation.
- Add only source-stated follow-up work. Keep support and backup IDs relevant and non-overlapping; an empty backup list is better than an irrelevant page.

## 6. Finalize once and inspect

Copy `plan.template.json` to `semantic_plan.json`, make targeted edits by existing page/QA ID, and set `planner=agent` only after actual scientific and narrative review. Fill `contract_values` from the actual case and update `change_log` and `uncertainty` honestly.

Run finalize once, then inspect `result.json`, `render_report.json`, `preservation_report.json`, and every final PNG. Correct failed evidence, fit, visual, notes, contract, or export checks through the plan. Reserve time for this final export; do not spend the budget on a preliminary fallback render.
