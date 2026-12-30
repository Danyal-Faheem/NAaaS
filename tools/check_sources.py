"""The worker skips Articles of a Source it doesn't know, so both lists must name the same Sources and languages."""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def listed(path):
    for node in ast.parse((ROOT / path).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SOURCES":
            return node.value.elts
    sys.exit(f"no SOURCES in {path}")


collector = set()
for call in listed("collector/sources.py"):
    fields = {k.arg: getattr(k.value, "value", None) for k in call.keywords}
    collector.add((fields["key"], fields["lang"]))
worker = {(t.elts[0].value, t.elts[2].value) for t in listed("worker/naaas/run.py")}
if collector != worker:
    sys.exit(f"only in the collector: {sorted(collector - worker)}; only in the worker: {sorted(worker - collector)}")
print(f"{len(worker)} Sources, the same in the collector and the worker")
