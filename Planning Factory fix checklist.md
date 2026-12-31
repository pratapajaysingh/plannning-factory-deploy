## Latest Fedora verification · 29 December 2026

[Recipe and gym completed](docs/live_outputs/verification/fedora-verification.md) without QA overrides. The recipe run asked about data sources, scaling and failures before any budget question. All 11 selected products were reviewed via text. Attendance was blocked by glossary QA. The fixes passed offline checks. Item 1 stays open pending full live verification. The proof checkbox for one completed recipe run is now supported by saved evidence.

## Verification update · 29 December 2026

[The Fedora run](docs/live_outputs/verification/nemotron-live-review.md) asked about failure cases, recipe sources and scaling without administrative padding. Item 1 remains open pending a successful full replay. All 12 selected products failed Explorer with HTTP 503, leaving no synthesis or idea evaluation. All three final QA sets passed. The subsequent sandbox replay stopped at DNS. Recovery changes passed mocked tests only.

## Verification update · 28 December 2026

Item 1 stays open. [Final live evidence](docs/live_outputs/verification/README.md) shows all three cases stopped at intake during DNS resolution. No current live outcome, pricing or QA approval is available. The 107 backend and 38 frontend tests passed, as did both type checks. Browser E2E was blocked before startup. The automated suite does not establish all nine items.

Item 4 is checked on automated evidence only. `test_item4_qa_blocks_without_named_override_and_blocks_export` forces failed checks, verifies rejection without a named reason and verifies blocked export. `test_verification_walks_real_gates_with_mock_providers` disqualifies an override from verification. Item 6 has partial coverage for unread products. See HANDOFF.md for remaining gaps.

## Test case that exposed the problems

> i want to make a app where i can input the number of people and select the dish i want to make then i will get the step by step recipe for the making and also get the amount accordingly.

The output added costing and inventory features, never asked where recipes come from, and shipped a backlog although QA had `passed: false`.

## Rules

- Tick a box only when its **Done when** line is proven by a test or by real output.
- Fixes must work for any request. No recipe-specific words or special cases in prompts or code.
- Do not delete or weaken an existing check to make it pass.

## P0: the product is wrong

- [ ] **1. Ask about the core loop first** (Gap Analyst, Griller) Cover user input, where the content or data comes from, processing or calculation, output, and edge cases. Ask these before budget, date or approver.  
    **Done when:** the test case asks where recipes come from and how amounts should scale, before any budget question.
- [ ] **2. Research the right market** (Router, Sanitizer, Scout, Explorer) Build queries from the user's job. Score each competitor for whether it does that job, and drop those that don't.  
    **Done when:** no restaurant costing or POS product is kept for the test case, and each kept competitor has a one-line reason.
- [ ] **3. Stop scope creep** (Abstractor, Ideator, Critic, Originality Guard) Every idea must say how it helps the user's stated job. Reject it if it can't. Suggest at most 2 ideas, none accepted by default.  
    **Done when:** the test case produces no paywall, tagging, PDF export, cost cascade or checkout features.
- [x] **4. Make QA block the handoff** (QA, Handoff QA) If a required check fails after retries, stop. Continue only after a person overrides it, and record who and why.  
    **Done when:** a test with a failing check produces no backlog without an override.

## P1: the documents are weak

- [ ] **5. Separate requirements from project notes** (Extractor, Integrator, PRD Composer) Keep features and quality requirements apart from budget, date, approver, success measure and "nothing is missing".  
    **Done when:** none of those five appears as a numbered requirement.
- [ ] **6. Report research honestly** (Synthesizer, Writer, Checker) Count only products that were actually read. No "none of the products do X" claim unless the collected features support it.  
    **Done when:** a blocked page is listed as not reviewed, and a test rejects a claim that contradicts the feature list.
- [ ] **7. Write a readable PRD** (PRD Composer) Short, complete title. Plain-language problem statement. v2 and Future items stay out of Goals. "I don't know" is an open question, not an assumption.  
    **Done when:** all four hold for the test case.
- [ ] **8. Make issues buildable** (Slicer) Each issue has concrete example values, at least one failure case, and what it excludes. No two issues deliver the same behaviour. An issue that depends on an unanswered question is not marked `afk`.  
    **Done when:** there is an example like "200 g for 4 people becomes 300 g for 6", plus cases for zero people and a missing recipe.
- [ ] **9. Fix coverage and score** (Handoff QA, scoring) Coverage must count every approved MVP requirement. A failed QA must be visible next to the star score.  
    **Done when:** a test with an uncovered requirement fails the coverage check.

## Proof it works

- [ ] Automated tests for items 1 to 9 pass.
- [x] One live run of the test case, with output files saved.
- [ ] Three unrelated requests also run cleanly (for example: a gym booking app, a shop inventory website, a student attendance tool).
- [ ] A short report lists what changed, what still fails, and token cost before and after (before: 66,784 tokens).