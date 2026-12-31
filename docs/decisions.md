# Decisions

Choices made where the documents were silent, unclear or did not match the image.

## Tools
1. **Python 3.14, TypeScript 5.9, ESLint 9, pnpm 10.** TypeScript 7 and newer pnpm did not work with the other tools or on this Windows machine.
2. **`make.cmd` and `scripts/tasks.py`.** Windows has no `make`. The Makefile and `make.cmd` call the same Python script.
3. **Free ports.** If 8000 or 3000 is in use, `make dev` takes the next free port.
4. **One bundled font, Geist**, so demo mode needs no network. The spec asked for Fredoka in headings. It was replaced in the redesign because the rounded letters made the tool look like a toy.
5. **Git history.** Most API work for M3 to M7 is inside the M1 commit, because the workflow was built and tested as one piece. Later commits add the screens for each milestone.

## Map
6. **The image is 1280 × 720.** The spec's anchors are for 1344 × 756, so they are divided by 1.05 and then tuned by eye.
7. **The web copy of the map is cleaned.** The printed ring, title plate and quest card are removed because the app draws them live. The paper around the rooms is cut out, so the map sits on the dark page. The original in `docs/assets` is unchanged.
8. **Labels follow the spec where the image has typing errors:** station 23 is not "30", the seals read "APPROVE", and Sanitizer (7) gets a label.
9. **"Reference only" shelf (station 0).** Unapproved research and ideas go there after Gate 3, so they are visibly outside the scope.
10. **Lucide icons in the app.** Emoji are used only in exported Markdown.
11. **Zoom buttons and scrolling on small screens** in place of a custom pinch gesture. The browser's own pinch zoom still works.

## API and events
12. **`crate_id` in crate events.** The spec's `id` clashed with the event id.
13. **`station.skipped` event** and a `station` and `reason` on `loop.retry`, so the map can show skipped rooms and say what a guard caught.
14. **Extra endpoints:** `/runs/{id}/log`, `/runs/{id}/retry`, `/projects/{id}/packet`, `/client/{token}`, `/agents/{id}/prompt`.
15. **Progress never goes backwards**, also during retries.

## Workflow
16. **When two retries are used up, a person decides:** ideas at an extra originality gate, the brief at Gate 2, client rounds at Gate 3, the backlog at Gate 4.
17. **At least three client questions.** If fewer are needed, short closing questions fill the list.
18. **"Ask the client" is never an answer.** If that is the suggestion, the question goes to the client and nothing is recorded as decided.
19. **Demo competitors are called "Sample product"**, with example.com addresses, so nobody mistakes them for research.
20. **After a refresh the map shows first**, with a notice for the open decision. New decisions open by themselves, in a panel beside the map.
21. **Stress tests are in More options.** They work only in demo mode.
22. **The accessibility scan skips one rule** (`label-content-name-mismatch`), because the spec fixes the station labels as "Station 4, Griller, working".

## Redesign
23. **Decisions sit beside the map, not on top of it.** The camera moves to the room that needs you. On small screens the panel comes up from the bottom.
24. **Night shift, chosen from three looks.** The page is dark and quiet, so the map is the bright thing on screen. Gold marks the next step.
25. **One click answers a question.** "Use suggestions for the rest" finishes the interview. These answers are still recorded as yours, and the client is asked to confirm them.
26. **"Watch the demo" plays every person, the client included.** It works only with sample data, says so on screen, and signs as "Demo player". Take over stops it at any point.
27. **"Answer here" for a client in the room.** It shows the client form in the panel, with a note that the answers are recorded as the client's words.
28. **The project name is optional.** It is taken from the first sentence of the request.
29. **Station labels use normal capitals** ("Gap Analyst"), larger than the printed ones, because small capitals were hard to read from a distance.
