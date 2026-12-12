"""Compare full template compilation using two Jinja2 src directories."""

import argparse
import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from timeit import Timer

BENCH = Path(__file__).resolve().parents[1]
CHILD = """{% extends 'layout.html' %}
{% block title %}{{ title|upper }}{% endblock %}
{% block body %}{% for row in rows %}{{ row.name }}{% endfor %}{% endblock %}"""
LAYOUT = "<title>{% block title %}{% endblock %}</title>{% block body %}{% endblock %}"
REPEATS = {"orders": 100, "inheritance": 100, "batch": 2}
LEXER_REPEATS = {"lex_lf": 8, "compile_lf": 8, "compile_crlf": 8, "compile_tags": 6}


def worker(src, catalog, reverse, lexer):
    sys.path.insert(0, str(src))
    import jinja2
    from jinja2 import Environment, FileSystemLoader

    assert Path(jinja2.__file__).resolve().parent == src / "jinja2"
    env = Environment(loader=FileSystemLoader(catalog), autoescape=True)
    output = catalog.parent / "compiled.zip"
    orders = (BENCH / "orders.html").read_text("utf-8")

    def build():
        env.compile_templates(output, zip="stored", ignore_errors=False)

    jobs = {
        "orders": lambda: env.compile(orders),
        "inheritance": lambda: env.compile(CHILD),
        "batch": build,
    }
    repeats = REPEATS.copy()
    if lexer:
        html = "<p>Daily overview of orders, customers and amounts.</p>\n" * 1024
        crlf = html.replace("\n", "\r\n")
        tags = "<li>{{ order.id }}: {{ order.amount }}</li>\n" * 64
        jobs.update(
            lex_lf=lambda: list(env.lex(html)),
            compile_lf=lambda: env.compile(html),
            compile_crlf=lambda: env.compile(crlf),
            compile_tags=lambda: env.compile(tags),
        )
        repeats.update(LEXER_REPEATS)
    times = {}
    for name in reversed(jobs) if reverse else jobs:
        run = jobs[name]
        for _ in range(3):
            run()
        times[name] = Timer(run).timeit(repeats[name]) * 1e6 / repeats[name]
    return {"us": times, "zip_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


def compare(baseline, candidate, catalog, lexer):
    # Reuse the paired block estimator from the existing Jinja2 report.
    sys.path.insert(0, str(BENCH))
    from compare import summary

    blocks = []
    for i in range(20):
        order = ("baseline", "fork", "fork", "baseline")
        if i % 2:
            order = ("fork", "baseline", "baseline", "fork")
        block = []
        for label in order:
            src = baseline if label == "baseline" else candidate
            cmd = [sys.executable, "-B", __file__, "--worker", str(src), str(catalog)]
            if lexer:
                cmd.append("--lexer")
            if i // 2 % 2:
                cmd.append("--reverse")
            data = json.loads(
                subprocess.check_output(
                    cmd, env={**os.environ, "PYTHONHASHSEED": str(i)}
                )
            )
            block.append({"build": label, **data})
        blocks.append(block)

    digests = {row.pop("zip_sha256") for block in blocks for row in block}
    if len(digests) != 1:
        raise ValueError("The generated archives differ")
    repeats = {**REPEATS, **LEXER_REPEATS} if lexer else REPEATS
    for name in repeats:
        old, new, ratio, low, high = summary(blocks, name, baseline="baseline")
        print(
            f"{name}: {old:.2f} -> {new:.2f} us, {ratio - 1:+.2%} "
            f"[{low - 1:+.2%}, {high - 1:+.2%}]"
        )
    return {
        "python": sys.version,
        "markupsafe": version("MarkupSafe"),
        "compiler_sha256": {
            label: hashlib.sha256((src / "jinja2/compiler.py").read_bytes()).hexdigest()
            for label, src in (("baseline", baseline), ("fork", candidate))
        },
        "lexer_sha256": {
            label: hashlib.sha256((src / "jinja2/lexer.py").read_bytes()).hexdigest()
            for label, src in (("baseline", baseline), ("fork", candidate))
        },
        "zip_sha256": digests.pop(),
        "repeats": repeats,
        "blocks": blocks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--lexer",
        action="store_true",
        help="also time multiline HTML and tag-heavy templates",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--reverse", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(
            json.dumps(
                worker(
                    args.baseline.resolve(), args.candidate, args.reverse, args.lexer
                )
            )
        )
        return

    with TemporaryDirectory() as temp:
        catalog = Path(temp) / "templates"
        catalog.mkdir()
        (catalog / "layout.html").write_text(LAYOUT, "utf-8")
        orders = (BENCH / "orders.html").read_text("utf-8")
        for i in range(30):
            (catalog / f"orders{i}.html").write_text(orders, "utf-8")
            (catalog / f"child{i}.html").write_text(CHILD, "utf-8")
            (catalog / f"simple{i}.html").write_text("Hello {{ name }}!", "utf-8")
        result = compare(
            args.baseline.resolve(), args.candidate.resolve(), catalog, args.lexer
        )
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
