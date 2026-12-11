# Minimal invocation example

`case.json` and `source.md` are a **synthetic example**, not a formal test case, a real paper, or a prepared competition answer. `narrative_review.md` illustrates the review-record format for the same synthetic material; do not reuse its scientific wording for another case.

From the installed Skill directory, place the two example files together and run:

```sh
python3 run.py --case /path/to/examples/case.json --out /tmp/presentation-example
```

Expected illustrative outputs include `deck.pptx`, `deck.pdf`, `page-01.png` through the final page, `outline.json`, `evidence_map.json`, `qa.json`, `tradeoffs.md`, and `result.json`. Actual content and status depend on the available renderer and source verification; no score or benchmark result is implied.

For agent-reviewed operation, first run with `--phase prepare`. Read the generated `review_packet.json` and actual sources, follow `references/semantic-review.md`, and write `narrative_review.md`. Then copy the generated work file `plan.template.json` to `semantic_plan.json`, make targeted revisions against the actual sources and `schema/plan.schema.json`, and run finalize once:

```sh
python3 run.py --case /path/to/case.json --out /app/output --phase finalize --plan /app/work/presentation-organizer/semantic_plan.json
```
