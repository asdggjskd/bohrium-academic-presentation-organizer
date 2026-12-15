---
name: audience-evidence-presentations
description: Use when asked to organize, adapt, or edit an evidence-based academic presentation for a specified audience, duration, slide limit, template, or starting deck; 按听众与时长组织学术汇报、生成可编辑PPT并保留逐页证据映射。Reads /input/case.json and real sources, then writes /app/output/result.json, editable slides, notes, QA, and rendered previews.
---

# Audience- and evidence-aware presentation organization

## Workflow
1. Read `/input/case.json` and `/input/task.md`; treat the actual files and `output_contract` as authoritative. Work only under `/app/work` and `/app/output`.
2. From any cwd, run `python3 /skills/weekly-skill/run.py --case /input/case.json --out /app/output`. This writes an honest early result, source/asset inventory, layout map, source-grounded fallback deck, and `/app/work/presentation-organizer/plan.template.json`.
3. Read the actual source pages, `/app/output/source_inventory.json`, `/app/output/layout_map.json`, `/app/work/presentation-organizer/case_snapshot.json`, and relevant text in `source_text.json`. Inspect source figures/tables and the registered caption, bbox, and crop availability; never infer a visual from a label alone. When a registered source visual directly supports the page's main result or comparison, prefer it over a text-only substitute; otherwise use no visual rather than decorative imagery.
4. Copy `plan.template.json` to `semantic_plan.json`. Follow `/skills/weekly-skill/schema/plan.schema.json`; set `planner=agent` only after scientific and narrative review. Establish the main evidence spine before editing: problem → mechanism → primary result with its own control/comparator → limitations → conclusion. A control or ablation is not an outcome; never chain unrelated topics or studies into one causal sequence. Replace any remaining generic QA or notes with case-specific scientific challenges and delivery guidance.
5. Make every main and appendix page carry one complete claim, calibrated `evidence_strength` plus `strength_basis`, concise on-slide support, and verbatim source evidence with physical page or line locators. Each `selection_reason` must identify the specific audience concern or prior-knowledge gap served and why the page occupies its current position; interchangeable reasons are insufficient. Adapt terminology and emphasis to that audience. When supplied by the same source, keep the named comparator, absolute values, relative change, conditions, and limitation together across the claim/bullets/notes. Use informative titles and full-sentence notes that add interpretation, emphasis, transitions, and delivery guidance rather than keyword strings or page repetition.
6. Preserve exact/max slide limits and their appendix scope. If no count is fixed, derive it from net speaking time after Q&A reserve. Use the active audience route's timing weights, allocate integer seconds exactly, and keep appendix at zero seconds. Compress background and generic context before the primary result/comparator and limitations. Delivery notes must fit the assigned seconds and identify optional detail to omit under time pressure without dropping the core claim or evidence boundary.
7. Record omitted/downgraded content and audience/time reasons in `tradeoffs`; supply at least 8 distinct QA items with relevant support/backup IDs, resolving every ID after reordering. Each answer must start with a direct, source-bounded answer rather than restating the question: name the control/comparator for control questions, reconcile absolute and relative values for numerical questions, and state the applicable population/conditions for limitation questions.
8. Fill `contract_values` for every original `output_contract` key with the required type and artifact/value. Never invent source content or a field value; identify missing information instead.
9. Finalize with `python3 /skills/weekly-skill/run.py --case /input/case.json --out /app/output --phase finalize --plan /app/work/presentation-organizer/semantic_plan.json`.
10. Inspect `result.json`, `render_report.json`, `preservation_report.json`, every actual `page-*.png`, and the final `notes.md`/`qa.json`. Correct clipping, overlap, excessive text density, keyword-style delivery text, content that cannot reasonably fit its assigned seconds, orphaned result/control pairs, and answers that do not address the question. A starting deck must retain original visuals and notes; every removal must be logged. If a check fails or rendering is clipped, fix the plan and rerun finalize; do not hand-edit status or verification.

## Validation
- Every evidence quote must occur verbatim after whitespace/Unicode normalization in the cited original; every scientific number in a claim/bullet must occur in its evidence.
- Weak/speculative evidence must not use conclusive wording. Keep measured results, interpretation, and hypotheses distinct.
- When four or more main pages are allowed, include problem, method, result, and conclusion; add limitations at six or more. Shorter fixed decks use condensed roles without adding pages. Tradeoffs must make selection auditable.
- Use only a registered `asset_id` whose explicit label or caption matches the page claim. If association is uncertain, use `visual.type=none` and record the limit; never select the largest page image.
- Confirm PPTX, PDF, and PNG page counts agree; previews must be rendered from the final PPTX and be nonblank. The final PDF must retain every native title, claim, and bullet. Confirm notes are embedded and starting-deck visuals/notes are preserved.
- `result.json` must contain `case_id`, all original contract keys at the root, separate parse/case states, sources, uncertainty, and change records. `complete` requires every critical check to pass.

## Failure modes
| Symptom | Required action |
|---|---|
| Missing required case field or unreadable source | Preserve `result.json`; use `blocked` with `missing_information`, never fabricate. |
| Invalid evidence or unsupported number | Correct the claim/quote/locator and rerun; otherwise `incomplete`. |
| Missing template/start deck or source figure | State the exact limit; do not substitute a blank template or invented visual. |
| Missing font | Use the discovered fallback and record substitution. |
| No LibreOffice/PowerPoint renderer | Retain the editable PPTX, omit mock previews, record `renderer=missing`, and use `incomplete`. |
| Budget pressure | Keep the valid fallback and partial outputs; improve the semantic plan incrementally. |

## Budget
One case per invocation; 900 seconds and 64 model requests. Do not call external APIs from scripts. The rule-based pass preserves a deliverable before semantic review.
