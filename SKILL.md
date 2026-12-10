---
name: audience-evidence-presentations
description: Use when asked to organize, adapt, or edit an evidence-based academic presentation for a specified audience, duration, slide limit, template, or starting deck; 按听众与时长组织学术汇报、生成可编辑PPT并保留逐页证据映射。Reads /input/case.json and real sources, then writes /app/output/result.json, editable slides, notes, QA, and rendered previews.
---

# Audience- and evidence-aware presentation organization

## Workflow
1. Read `/input/case.json` and `/input/task.md`; treat the actual files and `output_contract` as authoritative. Work only under `/app/work` and `/app/output`.
2. From any cwd, run `python3 /skills/weekly-skill/run.py --case /input/case.json --out /app/output`. This writes an honest early result, source inventory, layout map, rule-based fallback deck, and `/app/work/presentation-organizer/plan.template.json`.
3. Read the actual source pages, `/app/output/source_inventory.json`, `/app/output/layout_map.json`, `/app/work/presentation-organizer/case_snapshot.json`, and relevant text in `source_text.json`. Inspect source figures/tables rather than inferring them from labels.
4. Copy `plan.template.json` to `semantic_plan.json`. Follow `/skills/weekly-skill/schema/plan.schema.json`; set `planner=agent` only after scientific and narrative review. Replace generic fallback QA with case-specific questions.
5. Make every main and appendix page carry one claim, a calibrated `evidence_strength`, concise on-slide support, an audience/position-specific `selection_reason`, non-repetitive notes, and verbatim source evidence with physical page or line locators.
6. Preserve exact/max slide limits and their appendix scope. If no count is fixed, derive it from time. Allocate integer seconds across main slides; methods use 1.5× and results 0.7× weights before normalization. Keep appendix at zero seconds.
7. Record omitted/downgraded content and reasons in `tradeoffs`; supply at least 8 distinct QA items covering applicable method/mechanism, data, controls, limitations, reproducibility, and interpretation. Resolve every support/backup slide ID after reordering.
8. Fill `contract_values` for every original `output_contract` key with the required type and artifact/value. Never invent source content or a field value; identify missing information instead.
9. Finalize with `python3 /skills/weekly-skill/run.py --case /input/case.json --out /app/output --phase finalize --plan /app/work/presentation-organizer/semantic_plan.json`.
10. Inspect `result.json`, `render_report.json`, and the actual `page-*.png` images. If a check fails or rendering is clipped, fix the plan and rerun finalize; do not hand-edit status or verification.

## Validation
- Every evidence quote must occur verbatim after whitespace/Unicode normalization in the cited original; every scientific number in a claim/bullet must occur in its evidence.
- Weak/speculative evidence must not use conclusive wording. Keep measured results, interpretation, and hypotheses distinct.
- When four or more main pages are allowed, include problem, method, result, and conclusion; add limitations at six or more. Shorter fixed decks use condensed roles without adding pages. Tradeoffs must make selection auditable.
- Confirm PPTX, PDF, and PNG page counts agree; previews must be rendered from the final PPTX and be nonblank. Confirm notes are embedded.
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
