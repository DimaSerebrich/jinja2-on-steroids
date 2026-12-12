"""Unprofiled full-page lookup control, component replays and compilation phases."""

import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import timeit
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent
MISSING = object()


def optional_getattr(self, obj, name):
    value = getattr(obj, name, MISSING)
    if value is not MISSING:
        return value
    try:
        return obj[name]
    except (TypeError, LookupError, AttributeError):
        return self.undefined(obj=obj, name=name)


def worker(packages, reverse):
    sys.path.insert(0, str(packages))
    from jinja2 import Environment
    from jinja2.filters import do_format
    from markupsafe import Markup, escape, _escape_inner

    workload = runpy.run_path(str(REPORT/"compare.py"))["make_workload"]
    cold, cached = workload()
    original = cached()
    expected = json.loads((REPORT/"upstream-vs-36ff718.json").read_text())["common"]
    assert hashlib.sha256(original.encode()).hexdigest() == expected["html_sha256"]
    with patch.object(Environment, "getattr", optional_getattr):
        assert cached() == cold() == original
    # Measure the full page with a single change in its field lookup wrapper.
    base_getattr = Environment.getattr
    times = {k: [] for k in ("normal", "optional")}
    order = tuple(reversed(times)) if reverse else tuple(times)
    for mode in (*order, *reversed(order)):
        with patch.object(Environment, "getattr", base_getattr if mode=="normal" else optional_getattr):
            timer = timeit.Timer(cached)
            timer.timeit(10)
            times[mode].append(timer.timeit(200)*1e6/200)

    captured = []
    def record(value):
        captured.append(value)
        return escape(value)
    with patch("jinja2.runtime.escape", record):
        _, replay_page = workload()
        captured.clear()
        assert replay_page() == original
    assert len(captured) == 401
    texts = tuple(_escape_inner(str(x)) for x in captured)
    orders = inspect.getclosurevars(cached).nonlocals["orders"]
    cents = [o["cents"] for o in orders]
    def escape_page():
        for x in captured:
            escape(x)
    def wrap_page():
        for text in texts:
            Markup(text)
    def format_page():
        for value in cents:
            do_format("%.2f", value / 100)
    components = {}
    for fn in (escape_page, wrap_page, format_page):
        t = timeit.Timer(fn)
        t.timeit(10)
        components[fn.__name__] = t.timeit(400)*1e6/400

    # These three Environment methods run sequentially within a real compile.
    # Outside time also includes environment setup, template creation and render.
    phases = {key: 0 for key in ("_parse", "_generate", "_compile")}
    def timed(fn):
        def call(*args, **kwargs):
            start = time.perf_counter_ns()
            try:
                return fn(*args, **kwargs)
            finally:
                phases[fn.__name__] += time.perf_counter_ns() - start
        return call
    from contextlib import ExitStack
    with ExitStack() as stack:
        for k in phases:
            stack.enter_context(patch.object(Environment, k, timed(getattr(Environment,k))))
        for _ in range(8):
            cold()
        for key in phases:
            phases[key] = 0
        start = time.perf_counter_ns()
        for _ in range(80):
            cold()
        total = time.perf_counter_ns() - start
        phases["other_including_render"] = total - sum(phases.values())
    return {"page_us": times, "replay_us": components,
            "phase_us": {k:v/80000 for k,v in phases.items()}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--packages", type=Path, required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--worker", action="store_true")
    p.add_argument("--reverse", action="store_true")
    args = p.parse_args()
    if args.worker:
        print(json.dumps(worker(args.packages, args.reverse)))
    else:
        if not args.out:
            p.error("supply --out")
        runs = []
        with tempfile.TemporaryDirectory() as empty:
            for i in range(20):
                cmd = [sys.executable, "-B", "-P", "-S", "-X", "listcomp_range",
                       "-X", f"pycache_prefix={empty}", __file__, "--worker",
                       "--packages", args.packages]
                if i%2:
                    cmd.append("--reverse")
                env = {**os.environ, "PYTHONHASHSEED": str(i+1), "PYTHONPATH": ""}
                runs.append(json.loads(subprocess.check_output(cmd, env=env)))
        args.out.write_text(json.dumps(runs, indent=2)+"\n")
