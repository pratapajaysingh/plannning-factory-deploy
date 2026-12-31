Implement improvement.md in this repo, tracking checklist.md.

- One phase per session, in order. Start at the first unticked item.
- Read only files an item names, plus their tests.
- Each item: add a failing test, make the smallest fix, run `LLM_MODE=mock BROWSER_ENABLED=false make test`, tick it. Prompt-only items: tick after the suite passes and note "not verified live".
- Keep existing local changes (pnpm-workspace.yaml, scripts/tasks.py, providers.py, llm.py).
- Never open or print .env. No live model calls, new dependencies or commits.
- If code contradicts the plan, stop and say why.
- Finish with: items done, test result, open issues. Under 10 lines.
