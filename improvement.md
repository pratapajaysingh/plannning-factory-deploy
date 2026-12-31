# Planning Factory: improvements

Paths are relative to the repo root. Do phases in order. Each item says what to change and how to prove it.
For a prompt change, add a new `.v2.md` file in `apps/api/prompts/` (highest version wins).

## Phase 1: correctness

**1.1 Non-English "yes" overwrites a requirement**
- Where: `apps/api/factory/stations.py`, `s20_answer_integrator` (the `agreed` regex).
- Change: when the answer confirms an existing requirement (`d["requirement_id"]`):
  - equals `q["options"][0]`: keep the text, mark confirmed.
  - equals `q["options"][1]`: do not confirm and do not replace the text.
  - matches a yes word (include `हाँ`, `हां`, `haan`, `han`): keep the text.
  - other free text: keep current behaviour.
- Test: a Hindi yes keeps the text; a Hindi no leaves it unconfirmed.

**1.2 Non-goals invert "avoid" ideas**
- Where: `stations.py`, `s22_prd` (`excluded`).
- Change: leave out ideas with `bucket == "avoid"`.
- Test: an unaccepted "avoid" idea is not in `prd.non_goals`.

**1.3 Problem section is the cut-off title**
- Where: `s22_prd` and `prd_composer` prompt.
- Change: pass the text of source document `request` (max 2000 characters). The prompt uses it for `problem` only; requirements still come only from approved items.
- Test: the composer input holds the request text.

**1.4 Non-buildable items forced into issues**
- Where: `apps/api/factory/rules.py`, `coverage`; `render.py`, `prd_markdown`.
- Change: coverage skips `category == "constraint"` and `area` in `budget, deadline, success, users`. List skipped constraints under a "Constraints" heading in the PRD.
- Test: a budget item needs no slice; a feature still does.

**1.5 Backlog can be approved while checks fail**
- Where: `apps/api/factory/gates.py` (gate4) and its form in `apps/web`.
- Change: approving with a failed check needs `override: true`, set by an explicit checkbox. Record the override in state and show it in exports.
- Test: approval without override is rejected.

## Phase 2: research

**2.1 Weak competitors** (`scout` prompt): accept only products that analyse or run AI workflows. Reject code repositories, documentation pages, articles. Returning fewer is better than padding.

**2.2 Poor flows** (`explorer` prompt): `flow` means steps a user takes inside the product. Not site navigation or "book a demo". Return `[]` if the page does not show it. Feature names: 2 to 5 words, generic.

**2.3 Feature comparison never overlaps**
- Where: `schemas.py` `SynthesisOut`, synthesizer station and prompt.
- Change: add optional `matrix: [{feature, products[]}]`, where the model merges features that mean the same. Code drops unknown product names. Keep the exact-match matrix as fallback when empty.
- Test: two differently worded versions of one feature give one row with two products.

**2.4 No user complaints**
- Where: `stations.py`, `explore_one`.
- Change: in live mode with a search key, search `"<product name> complaints reviews"` and pass the cleaned snippets as `reviews`. A failed search must not fail the station.
- Test: with a stub search, snippets reach the explorer input.

## Phase 3: innovation and questions

**3.1 Ideas ignore the project language**: pass `language` to every station whose output a person reads (explorer, abstractor, ideator, critic, synthesizer). `_shared.md` already asks for it.

**3.2 Ideas repeat requirements** (`ideator` prompt): no idea may restate an item in `requirements`. No scope or process advice. Each description ends with what none of the studied products does.

**3.3 Recommendations are advice, not answers** (`gap_analyst`, `griller` prompts): `recommend`/`recommended` must be a concrete choice with a value ("Web app, n8n JSON upload"), never "choose", "pick" or "agree". If no sensible value exists, return `Ask the client`.

**3.4 Key question missing** (`config/checklists/generic.yaml`): add a blocking area "input and platform": what is processed, in which format, from which tool. Follow the file's existing structure.

## Phase 4: fewer tokens

**4.1** `llm.py` `_live`: serialise schema and input with `separators=(",", ":")`. Drop schema `title` entries whose value is a string (keep properties named `title`).
**4.2** `stations.py` `slim`: omit empty fields.
**4.3** `next_grill_question`: send only research `summary` and `table_stakes`, not the full matrix.
**4.4** `providers.py`: lower `MAX_TEXT` from 12000 to 6000.
- Test: same input before and after; record total tokens and compare the PRD by eye.

## Later
- Let the user choose the output language (Hinglish input currently yields mixed Hindi and English).
- Capability table per competitor: detect, fix, test, human approval.
