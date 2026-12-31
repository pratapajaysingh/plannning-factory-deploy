# Three-minute demo

**The pitch (30 seconds).** Projects fail when a guess gets written down as if the client had said it. Planning Factory takes a vague message and works out what is known, what is a guess and what is missing. It asks you and the client. Developers only get what someone approved, and code proves each client quote.

## Before you start

Run `make dev` and open the app once. Set `MOCK_STATION_DELAY_MS=600` in `.env` for a faster run. Prepare one finished project as a backup.

## Script

| Time | Do | Say |
|---|---|---|
| 0:00 | Choose **Watch the demo**. | "Three short sentences from a client, and two mistakes planted on purpose." |
| 0:15 | Let it answer the first questions. | "Each crate is one requirement or one gap. Its color says how sure we are." |
| 0:35 | Choose **Take over**. Answer one question yourself, choose **Ask the client** once, then **Use suggestions for the rest**. | "One click per answer. My answers are never recorded as the client's." |
| 0:55 | Approve the products. | "Sample data here. Live mode uses real search." |
| 1:10 | Point at the top left corner. | "Both planted mistakes were caught by code, and sent back." |
| 1:25 | Approve the brief. Choose **Answer here** and hand over the keyboard. Accept one idea. | "This is all the client sees." |
| 2:00 | Approve the baseline and the backlog. | "Only approved items go through. The rest stays on the shelf." |
| 2:20 | Choose **See the proof**, then **Show proof** and **Compare with v1**. Open **Backlog**. | "Every item has proof, and developers start with S0." |
| 2:50 | Refresh the page. | "Everything is rebuilt from the event log." |

**No time to click?** Leave the demo running. It plays the whole workflow by itself in about 80 seconds.

**If a judge wants to try it:** type their own request in the form. The quotes come from their text. Say that demo mode uses simple rules, so the wording is plain.

## Honest score

Our own estimate with the hackathon rubric, for the version you see in demo mode.

| Criterion | Score | Why |
|---|---|---|
| Novelty | 7/10 | Multi-agent workflows exist. Tracking the origin of each requirement and checking it in code is less common. |
| Feasibility | 8/10 | The whole flow works. Live mode has not been tried with a real key. |
| Scalability | 6/10 | Postgres is supported but untested. Runs live inside one server process, and there is no login. |
| Impact | 7/10 | Unclear scope is a common, costly problem. Teams must change how they take in requests. |
| Demo-ability | 8/10 | Interactive and visual. One point lost for sample data. |
| Domain fit | 8/10 | Planning is the product, not an add-on. |
| **Total** | **44/60** | Below the rubric's target of 48. |

**The best way to raise it:** one recorded live run with a real request, then a login.
