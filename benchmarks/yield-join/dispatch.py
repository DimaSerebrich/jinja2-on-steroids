"""Estimate the yield/consumer cost using the generated report body itself."""

import argparse
import ast
from collections import deque
import inspect
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import timeit

REPORT = Path(__file__).resolve().parent.parent / "compare.py"


class DiscardYields(ast.NodeTransformer):
    def visit_Expr(self, node):
        if isinstance(node.value, ast.Yield):
            return ast.copy_location(ast.Expr(node.value.value), node)
        return self.generic_visit(node)


def worker(packages, reverse):
    sys.path.insert(0, str(packages))
    _, render = runpy.run_path(str(REPORT))["make_workload"]()
    env = inspect.getclosurevars(render).nonlocals
    template = env["template"]
    context = template.new_context({"orders": env["orders"]})
    root = template.root_render_func
    assert "".join(root(context)) == render()
    raw = template.environment.compile(REPORT.with_name("orders.html").read_text(), raw=True)
    tree = ast.parse(raw)
    root_def, = (f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "root")
    tree.body = [DiscardYields().visit(root_def)]
    namespace = root.__globals__.copy()
    exec(compile(tree, "<discarded-report>", "exec"), namespace)
    direct = namespace["root"]
    assert not inspect.isgeneratorfunction(direct) and direct(context) is None

    jobs = {"yield_and_drain": lambda: deque(root(context), maxlen=0),
            "evaluate_and_discard": lambda: direct(context)}
    order = tuple(reversed(jobs)) if reverse else tuple(jobs)
    timers = {k: timeit.Timer(v) for k, v in jobs.items()}
    for key in order:
        timers[key].timeit(10)
    # Keep producer and consumer timings adjacent within the same process.
    times = {k: [] for k in jobs}
    for key in (*order, *reversed(order)):
        times[key].append(timers[key].timeit(200) * 1e6 / 200)
    return times


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, required=True)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("binary", type=Path, nargs="?")
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.packages, args.reverse)))
    else:
        if not args.binary or not args.out:
            parser.error("supply an interpreter and --out")
        blocks = []
        with tempfile.TemporaryDirectory() as empty:
            for i in range(24):
                cmd = [args.binary, "-P", "-B", "-S", "-X", "listcomp_range",
                       "-X", f"pycache_prefix={empty}", __file__, "--worker",
                       "--packages", args.packages]
                if i % 2:
                    cmd.append("--reverse")
                env = {**os.environ, "PYTHONHASHSEED": str(i + 1), "PYTHONPATH": ""}
                blocks.append(json.loads(subprocess.check_output(cmd, env=env)))
        args.out.write_text(json.dumps(blocks, indent=2) + "\n")
