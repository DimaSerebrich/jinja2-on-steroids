"""Measure each change against a checkout containing only the first three changes."""

import argparse
import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from timeit import Timer

BENCH = Path(__file__).resolve().parents[1]
GROUPS = {
    "loop": ["compiler"],
    "binding": ["parser"],
    "visitor": ["visitor"],
    "params": ["idtracking"],
    "extensions": ["environment"],
    "babel": ["ext"],
    "groupby": ["filters"],
    "directory": ["environment", "_module_cache"],
    "combined": [],
}


def time_job(fn, number):
    fn()
    return Timer(fn).timeit(number) * 1e6 / number


def build_directory(incremental, cases=("clean", "unchanged", "one_edit")):
    from jinja2 import Environment, FileSystemLoader

    with TemporaryDirectory() as temp:
        source = Path(temp) / "templates"
        source.mkdir()
        output = Path(temp) / "modules"
        for i in range(500):
            (source / f"page{i}.html").write_text(
                f"page {i}: {{{{ value }}}}", "utf-8"
            )

        times = {}
        for case in cases:
            if case == "one_edit":
                (source / "page0.html").write_text("new {{ value }}", "utf-8")
            env = Environment(loader=FileSystemLoader(source))
            options = {"incremental_key": "test-v1"} if incremental else {}
            start = perf_counter_ns()
            env.compile_templates(
                output, zip=None, ignore_errors=False, **options
            )
            times[case] = (perf_counter_ns() - start) / 1000

        digest = hashlib.sha256()
        files = sorted(output.glob("tmpl_*.py"))
        assert len(files) == 500
        for file in files:
            digest.update(file.name.encode())
            digest.update(file.read_bytes())
        return times, digest.hexdigest()


def worker(src, group, candidate):
    sys.path.insert(0, str(src))
    from jinja2 import DictLoader, Environment
    import jinja2

    assert Path(jinja2.__file__).resolve().parent == src / "jinja2"
    env = Environment(autoescape=True)
    orders = (BENCH / "orders.html").read_text("utf-8")
    jobs = {}
    if group == "directory":
        return build_directory(candidate)
    if group in ("loop", "visitor", "combined"):
        jobs["compile_orders"] = (lambda: env.compile(orders), 80)
    if group in ("loop", "combined"):
        template = env.from_string(
            "{% for row in rows %}{{ row }}{% endfor %}"
        )
        for count in (1, 100, 1000):
            rows = ["x"] * count
            assert template.render(rows=rows) == "x" * count
            jobs[f"render_{count}"] = (
                lambda rows=rows: template.render(rows=rows),
                3000 if count == 1 else 200,
            )
    if group == "combined":
        sys.path.insert(0, str(BENCH))
        from compare import make_workload

        _, render = make_workload()
        expected = json.loads((BENCH / "library-fork.json").read_text())[
            "common"
        ]["html_sha256"]
        assert hashlib.sha256(render().encode()).hexdigest() == expected
        jobs["render_orders"] = (render, 200)
    if group == "binding":
        from jinja2.parser import Parser

        source = "<li>{{ row.name }} {{ row.id + 1 }}</li>\n" * 80
        tree = env.parse(source)
        parser = Parser(env, "")
        parser.subparse = lambda: tree.body
        jobs["bind_parsed_tree"] = (parser.parse, 50)
        jobs["parse_160_fields"] = (lambda: env.parse(source), 10)
    if group == "params":
        from jinja2.idtracking import Symbols

        sym = Symbols()
        for _ in range(4):
            sym = Symbols(sym)
        for i in range(12):
            sym.declare_parameter(str(i))
        jobs["dump_param_targets"] = (sym.dump_param_targets, 3000)
        macro = "{% macro outer(x) %}{% macro inner(y=x) %}{{ y }}{% endmacro %}{{ inner() }}{% endmacro %}"
        jobs["compile_macros"] = (lambda: env.compile(macro), 80)
    if group == "extensions":
        for count in (4, 32):
            ext = [f"ext{i}" for i in range(count)]
            env = Environment(
                loader=DictLoader(
                    {
                        f"page{i}.{ext[-1] if i % 2 else 'txt'}": ""
                        for i in range(4000)
                    }
                )
            )
            assert len(env.list_templates(ext)) == 2000
            jobs[f"list_{count}"] = (
                lambda env=env, ext=ext: env.list_templates(ext),
                30,
            )
    if group == "babel":
        from jinja2.ext import babel_extract

        src_bytes = b"{# NOTE translator #}\n{{ gettext('Message') }}\n" * 120
        for tags in ([], ["NOTE"]):

            def extract(tags=tags):
                return list(
                    babel_extract(io.BytesIO(src_bytes), ["gettext"], tags, {})
                )

            result = extract()
            assert len(result) == 120 and all(
                row[3] == (["translator"] if tags else []) for row in result
            )
            jobs["with_tags" if tags else "no_tags"] = (extract, 6)
    if group == "groupby":
        env = Environment(enable_async=True)
        tpl = env.from_string(
            "{% for k,g in rows|groupby('city') %}{{ g|length }};{% endfor %}"
        )
        rows = [{"city": f"city{i % 25}"} for i in range(1000)]

        async def stream():
            for row in rows:
                yield row

        async def render():
            return await tpl.render_async(rows=stream())

        with asyncio.Runner() as runner:
            assert runner.run(render()) == "40;" * 25
            return {
                "render_async": time_job(lambda: runner.run(render()), 40)
            }, None
    times = {name: time_job(fn, n) for name, (fn, n) in jobs.items()}
    if group == "combined":
        full, digest = build_directory(False, ("clean",))
        times["full_build_500"] = full["clean"]
        return times, digest
    return times, None


def compare(args):
    sys.path.insert(0, str(BENCH))
    from compare import summary

    results = {}
    with TemporaryDirectory() as temp:
        for group in args.group or GROUPS:
            modules = GROUPS[group]
            isolated = args.candidate
            if modules:
                isolated = Path(temp) / group
                shutil.copytree(args.baseline, isolated)
                for module in modules:
                    name = Path("jinja2") / f"{module}.py"
                    shutil.copyfile(args.candidate / name, isolated / name)
            blocks = []
            digests = set()
            for i in range(args.pairs):
                block = []
                order = (
                    ("baseline", "fork")
                    if i % 2 == 0
                    else ("fork", "baseline")
                )
                for label in order:
                    src = isolated if label == "fork" else args.baseline
                    cmd = [
                        sys.executable,
                        "-B",
                        __file__,
                        str(src),
                        str(isolated),
                        "--worker",
                        group,
                    ]
                    if label == "fork":
                        cmd.append("--candidate-worker")
                    times, digest = json.loads(
                        subprocess.check_output(
                            cmd, env={**os.environ, "PYTHONHASHSEED": str(i)}
                        )
                    )
                    digests.add(digest)
                    block.append({"build": label, "us": times})
                blocks.append(block)
            assert len(digests) == 1
            results[group] = {"blocks": blocks, "result_sha256": digests.pop()}
            for name in times:
                old, new, ratio, lo, hi = summary(
                    blocks, name, baseline="baseline"
                )
                print(
                    f"{group}/{name}: {old:.2f} -> {new:.2f} us, {ratio-1:+.2%} "
                    f"[{lo-1:+.2%}, {hi-1:+.2%}]",
                    flush=True,
                )
    if args.output:
        hashes = {}
        for label, directory in (
            ("baseline", args.baseline),
            ("candidate", args.candidate),
        ):
            digest = hashlib.sha256()
            for path in sorted((directory / "jinja2").glob("*.py")):
                digest.update(path.name.encode() + b"\0")
                digest.update(hashlib.sha256(path.read_bytes()).digest())
            hashes[label] = digest.hexdigest()
        args.output.write_text(
            json.dumps(
                {
                    "python": sys.version,
                    "markupsafe": version("MarkupSafe"),
                    "package_sha256": hashes,
                    "groups": results,
                },
                indent=2,
            )
            + "\n",
            "utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--group", choices=GROUPS, action="append")
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--worker", choices=GROUPS, help=argparse.SUPPRESS)
    parser.add_argument(
        "--candidate-worker", action="store_true", help=argparse.SUPPRESS
    )
    args = parser.parse_args()
    if args.pairs < 6:
        parser.error("a 95% median interval needs at least 6 pairs")
    if args.worker:
        print(
            json.dumps(
                worker(
                    args.baseline.resolve(), args.worker, args.candidate_worker
                )
            )
        )
    else:
        compare(args)
