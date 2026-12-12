"""Profile the two Jinja workloads, keeping timing runs separate."""

import argparse
import cProfile
import json
from pathlib import Path
import pstats
import re
import sys

from compare import make_workload


def profile_pages(render, pages):
    for _ in range(10):
        render()
    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(pages):
        render()
    profiler.disable()
    stats = pstats.Stats(profiler).strip_dirs()
    rows = []
    for (filename, line, func), (_, calls, own, cumulative, _) in stats.stats.items():
        # Built-in method names can contain a process-specific type address.
        name = re.sub(r" at 0x[0-9a-fA-F]+", "", func)
        rows.append({"function": name, "file": filename, "line": line, "calls": calls,
                     "self_ms": round(own * 1000, 3), "cumulative_ms": round(cumulative * 1000, 3)})
    rows.sort(key=lambda row: row["self_ms"], reverse=True)
    return {"pages": pages, "total_ms": round(stats.total_tt * 1000, 3), "calls": stats.total_calls,
            "top_20_by_self_time": rows[:20]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.packages.resolve()))
    compile_render, cached = make_workload()
    result = {"render_compiled": profile_pages(cached, 200),
              "compile_and_render": profile_pages(compile_render, 50)}
    args.output.write_text(json.dumps(result, indent=2) + "\n")
