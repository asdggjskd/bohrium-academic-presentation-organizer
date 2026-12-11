# Minimal invocation example

`case.json` and `source.md` are a **synthetic example**, not a formal test case, a real paper, or a prepared competition answer.

From the installed Skill directory, place the two example files together and run:

```sh
python3 run.py --case /path/to/examples/case.json --out /tmp/presentation-example
```

Expected illustrative outputs include `deck.pptx`, `deck.pdf`, `page-01.png` through the final page, `outline.json`, `evidence_map.json`, `qa.json`, `tradeoffs.md`, and `result.json`. Actual content and status depend on the available renderer and source verification; no score or benchmark result is implied.

For agent-reviewed operation, read `references/semantic-review.md`. Either copy the generated work file `plan.template.json` to a full `semantic_plan.json`, or use a compact patch by existing slide/QA ID. The bundled `compact_patch.json` demonstrates a complete review of all eight synthetic slides and QA items: it combines the primary result with its control, adds reproducibility to the main line, rewrites readable notes, and records real tradeoffs. Its scientific content is specific to the synthetic source and must never be copied into another case:

```sh
python3 run.py --case /path/to/examples/case.json --out /tmp/presentation-patched \
  --phase finalize --plan /path/to/examples/compact_patch.json
```

For a full plan, revise against the actual sources and `schema/plan.schema.json`, then run:

```sh
python3 run.py --case /path/to/case.json --out /app/output --phase finalize --plan /app/work/presentation-organizer/semantic_plan.json
```
