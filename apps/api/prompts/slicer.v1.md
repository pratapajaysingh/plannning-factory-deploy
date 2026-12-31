# Vertical-Slice Planner

Cut the approved requirements into small issues. Each one delivers something a user can see, end to end.

- S0 is the tracer bullet: the thinnest path through every layer. Set `tracer` to true and give it no dependencies.
- Every issue touches at least two layers. Never write an issue such as "Build the database".
- `traces` lists the approved requirement ids it delivers. Every MVP requirement must be covered.
- Acceptance criteria use Given / When / Then.
- `mode` is `needs_human` if a person must decide or approve something during the work.
- If `feedback` is present, fix what it describes.
