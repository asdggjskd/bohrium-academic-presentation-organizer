# Audience- and evidence-aware academic presentation organizer

## Purpose and scope

This Skill organizes **existing scientific material** into an editable, audience-specific presentation. It does not perform literature discovery, invent experiments, or generate replacement scientific figures. Its unit of work is one case: source material plus a report goal, audience, duration, slide constraint, and, when supplied, an actual template or starting deck.

The main contribution is an auditable chain from audience/time constraints to slide selection, per-page claims and evidence, speaker notes, QA preparation, and final-deck rendering. A deterministic fallback keeps the workflow executable without a model; the intended Harness workflow has the Agent revise the semantic plan against the actual sources before finalization.

## Invocation

```sh
python3 run.py --case /input/case.json --out /app/output
```

This default pass writes an early `result.json`, inventories actual inputs, extracts source text, builds a conservative extractive plan, assembles `deck.pptx`, attempts real rendering, and reports every failed check. For semantic review:

1. For the reviewed workflow, first run `python3 run.py --case /input/case.json --out /app/output --phase prepare`, then inspect `/app/work/presentation-organizer/source_text.json`, `case_snapshot.json`, the original materials, and `/app/output/layout_map.json`.
2. Copy `plan.template.json` to `semantic_plan.json` and edit it according to `schema/plan.schema.json`.
3. Run:

```sh
python3 run.py --case /input/case.json --out /app/output --phase finalize \
  --plan /app/work/presentation-organizer/semantic_plan.json
```

`--phase prepare` stops after producing the early result, source inventory, layout map, and plan template; the reviewed `prepare → finalize` path therefore performs only one Office export. `--work` can override the intermediate directory for local use. Every invocation is safe to repeat: slides are rebuilt from the original template/starting deck rather than appended to the previous output, and stale page previews are removed before each export attempt.

## Input behavior

- `case.json` may use common aliases for audience, duration, slide count, source files, template, and starting deck. `task.md` is read when present.
- PDF text is indexed by physical page. PPTX text is indexed by slide. Markdown, text, CSV, and JSON are indexed by line. Source SHA-256 values are retained. Captioned PDF figures/tables form an asset registry with source, page, label, caption, bbox, and crop availability; unrelated largest images are not used.
- `output_contract` accepts a plain mapping, a list of field definitions, or an object JSON schema. All original field names are mirrored at the `result.json` root. The Agent must use `contract_values` when a field requires a case-specific value or type that cannot be inferred safely.
- Exact slide counts are hard constraints. Maximum counts are not exceeded. Appendix pages count toward the total unless the task explicitly excludes them. If no count is given, the main deck is derived from the time budget.
- A supplied template or starting deck is opened with `python-pptx`; layout and placeholder mappings are recorded before and after assembly. Starting decks use preservative editing: original non-placeholder visuals remain, original notes are appended rather than replaced, existing body-placeholder geometry is retained where feasible, new content is checked against protected original-object rectangles, and trailing removals are explicitly logged. Source figures require a registered asset whose label/caption supports the page claim and whose placement does not collide with protected content.

## Outputs

| File | Content |
|---|---|
| `deck.pptx` | Editable text/placeholders, sourced images, embedded speaker notes |
| `deck.pdf`, `page-01.png`… | Actual final-PPTX export and per-page rasterization |
| `audience.json`, `outline.json`, `pages.json` | Audience model, page claims/evidence/selection rationale, editable slot representation |
| `timing.json` | Main-talk target, integer per-page allocation, Q&A reserve, assumptions, slide-count scope |
| `evidence_map.json` | Flattened page-to-source map with exact quotes and lookup results |
| `qa.json` | At least eight question/answer/source/support mappings when the material supports them |
| `tradeoffs.md`, `tradeoffs.json` | Omitted/appendix decisions, reasons, and evidence locators |
| `notes.md` | Readable per-page scientific speech with transitions, facts/comparisons, evidence scope, and audience-specific interpretation |
| `layout_map.json`, `render_report.json` | Template inheritance, real export/page checks, and final-PDF title/claim/bullet readback |
| `preservation_report.json` | Starting-deck shape actions, original visual preservation, appended notes, explicit removals, and new-content collision checks |
| `probe.json`, `source_inventory.json` | Actual runtime libraries, commands, fonts, source hashes, and captioned visual assets |
| `result.json` | Dynamic contract fields, `case_id`, separated states, artifacts, evidence, uncertainty, verification, and changes |

## Method and validation

Audience routes in `templates/audience_routes.json` alter narrative emphasis: group meetings foreground methods/risks, defenses foreground contribution/boundaries, and reviews foreground evidence/controls. The fallback prioritizes explicit primary results and absolute changes, keeps a matching control or relative result adjacent, and restricts supporting bullets to related evidence rather than unrelated future work. Results and conclusions expose a concise `evidence_scope`; QA pairs categories with compatible source pages and gives a direct answer before support and boundary. Timing weights are normalized to the available main-talk seconds; appendix pages do not consume talk time.

Evidence verification resolves each source alias and checks a contiguous quote after Unicode and whitespace normalization. It rejects wrong-page citations, ambiguous citations, unsupported scientific numbers, weak evidence phrased as proof, missing strength rationales or result/conclusion scope, notes that contain only page wording, generic/repeated notes or QA, unregistered visual associations, overlapping support/backup references, page-limit violations, time mismatch, and collisions with protected starting-deck objects. Final-PDF text readback checks native titles, claims, and bullets; preservation checks compare original picture hashes and chart/table identity. These checks reduce failure modes but do not replace scientific peer review or visual inspection.

`parse.status` describes input extraction (`ok/partial/failed`). `case_status` describes task completion (`complete/incomplete/blocked/failed`). Missing required inputs produce `blocked`; failed evidence or rendering after usable input produces `incomplete`; unexpected execution failure produces `failed`. A valid partial result is preferred to an optimistic `complete`.

## Dependencies and rendering

- Python 3.10+; `python-pptx`, PyMuPDF, and Pillow are required for the complete pipeline.
- LibreOffice (`soffice`/`libreoffice`) is preferred on Linux. On Windows, PowerPoint COM export is attempted when LibreOffice is unavailable.
- `pdftoppm` is used for PNG output when available; otherwise PyMuPDF rasterizes the **exported PDF**. PyMuPDF is not used to imitate a PPTX render.
- `fc-list` is used for font discovery when available. Font substitutions and PDF font observations are recorded. No runtime network access or external API is used.
- For a local environment only, missing Python libraries can be installed with `python3 -m pip install python-pptx pymupdf pillow`. Actual versions discovered during a run are reported by `probe.json`; the Skill does not mutate the evaluator environment.

## Boundaries and maintenance

Scanned PDFs without a text layer require OCR before claims can be verified. Vector-only or uncaptioned figures may remain without a reliable crop; the planner leaves the visual absent rather than guessing. Complex table semantics and visual relevance require Agent review. Preservation verifies picture hashes and chart/table identity, not every chart cell or nested OLE relationship. PDF text readback does not replace page-image inspection. If no real Office renderer is available, the PPTX is retained but the case is not marked complete. Custom narrative routes and timing weights belong in `templates/audience_routes.json`; interface changes belong in the schemas and `lib/caseio.py`, with both normal and missing-field tests repeated.

## Self-check

```sh
python3 check_pack.py .
python3 run.py --case examples/case.json --out /tmp/presentation-example
```

The bundled case is explicitly synthetic. For release, also delete one required field in a copied case and confirm `blocked`, alter one evidence quote and confirm `incomplete`, and inspect every rendered page. Package checks cover UTF-8/LF, YAML frontmatter, allowed extensions, file/size limits, symlinks, JSON syntax, and the public GitHub link.
