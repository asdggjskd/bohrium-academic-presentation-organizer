# Semantic review for an evidence-based academic presentation

Apply this review after reading the actual case, source pages, source inventory, layout map, and rule plan. It guides the Agent's semantic plan; it does not add fields to the case's original `output_contract`. The bundled synthetic patch illustrates the expected depth of review, but its scientific wording and evidence must never be reused for another case.

## Scientific main line

- Identify the primary result from the report goal and study design, not from the largest number or the longest paragraph. Keep its absolute values, relative change, and named control together or on adjacent pages.
- Retain enough problem and method detail to interpret that result. A conclusion must follow from the selected evidence and state its applicable population, workload, data, and conditions.
- Give each page one complete claim. A title is a concise message, the claim is a full sourced statement, and a bullet adds a comparison, mechanism, numerical detail, or boundary rather than repeating either one.
- Do not cut a claim in the middle of a clause. Do not use an unrelated future-work, reproducibility, or background sentence as a supporting bullet merely because it matches a keyword.
- Base `evidence_strength` on directness, controls, replication, uncertainty, and source wording. A significance word alone is not strong evidence; a scope restriction alone is not automatically weak evidence. Distinguish observations, interpretations, and hypotheses.

## Audience and timing

- Use the stated audience's prior knowledge, concerns, and objections to decide what needs explanation and what can be omitted. Do not merely replace the audience label or reorder generic headings.
- Check that page order and timing weights reflect the active route. Preserve exact/max page limits, appendix scope, integer timing, and Q&A reserve.
- For every omitted or demoted important candidate, make `tradeoffs` identify the audience/time reason and the destination. If compact patching changes sections or order, update affected tradeoffs and support/backup references.

## Readable speaker notes

Write notes in the plan language as speech the presenter can actually say. Across `transition`, `emphasis`, `pause`, and `delivery`, include:

- a specific link from the preceding page to the next scientific question;
- the page's key observation, comparison, or figure reading without copying every on-slide sentence;
- the evidence scope and an explicit distinction between sourced fact and interpretation;
- the implication or concern that matters to this audience.

Do not fill notes with production instructions such as “close the argument”, “use the seconds”, or “pause before the next title”. Timing is already recorded separately.

## Question and answer preparation

- Match the category to compatible evidence: controls require a named comparison/baseline or an explicit statement that it is absent; reproducibility requires configuration/protocol/dataset/seed details or an explicit evidence gap; limitations and generalizability require a real boundary.
- Start each answer with a direct response or “the material does not report this”. Follow with the supporting sourced fact and then the boundary. Do not answer a mechanism question with only a performance number.
- Keep support and backup IDs relevant and non-overlapping. A backup must be an existing appendix page; an empty backup list is better than a duplicate or irrelevant page.
- Preserve every scientific number and qualifier in the supporting evidence. Never invent sample sizes, variance, implementations, outcomes, or timelines to make an answer sound complete.

## Compact patch discipline

- Review every page before deciding what needs revision. Use `compact_patch_v1` for in-place page and QA updates; sound pages may remain unchanged, but the patch must contain at least one substantive slide or QA update. Use the full plan when adding/deleting pages or changing structure beyond the compact schema.
- List every semantically reviewed slide in `reviewed_slide_ids`; any modified slide must appear there. Updates and references resolve only against existing IDs.
- `slide_order`, when used, must contain every existing slide ID exactly once. Check main/appendix sections, timing, QA references, and tradeoffs after reordering.
- Preserve exact source quotes and physical locators. When revising a claim or answer, supply evidence that supports the new wording and all numbers; inherited evidence is not automatically semantically sufficient.
- Fill `contract_values` from the actual case. Record material edits and unresolved limits in `change_log` and `uncertainty`; never manufacture a value to satisfy a field.

Finalize, inspect every rendered page, and correct failed evidence, fit, visual, notes, contract, or export checks through the plan rather than editing result status.
