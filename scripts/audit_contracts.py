"""Run with apps/api/.venv/bin/python from the repository root. No provider calls."""
import ast
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("apps/api").resolve()))
from factory import graph, llm, settings  # noqa: E402

compiled = graph.build_graph(None).get_graph()
for station in settings.get_registry().stations:
    node = f"n{station.id}"
    print(json.dumps(dict(node=node, owner=station.name, inputs=station.inputs, outputs=station.outputs,
                          successors=[e.target for e in compiled.edges if e.source == node])))
for path in Path("apps/api/factory").glob("*.py"):
    tree = ast.parse(path.read_text())
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        keys = sorted({n.slice.value for n in ast.walk(fn) if isinstance(n, ast.Subscript)
                       and isinstance(n.value, ast.Name) and n.value.id == "s" and isinstance(n.slice, ast.Constant)})
        for call in ast.walk(fn):
            if isinstance(call, ast.Call) and ast.unparse(call.func) in ("ask", "llm.ask"):
                _, agent, schema, payload = call.args[:4]
                name = ast.literal_eval(agent)
                versions = [int(p.stem.split(".v")[-1]) for p in Path("apps/api/prompts").glob(f"{name}.v*.md")]
                tier = next((a.tier for a in settings.get_registry().stations if a.prompt == name), "mid")
                print(json.dumps(dict(owner=fn.name, direct_state_keys=keys, agent=name, version=max(versions),
                                      prompt_sha256=hashlib.sha256(llm.load_prompt(name).encode()).hexdigest(),
                                      schema=ast.unparse(schema), tier=tier, payload=ast.unparse(payload))))
