"""Time the article's candidate optimizations against the local Jinja2 source."""

import ast
import asyncio
import inspect
import io
import subprocess
import sys
import tarfile
from contextlib import nullcontext
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from timeit import Timer
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def prototype(module, name, original, replacement):
    """Compile one edited function in memory, including its original decorators."""
    source = inspect.getsource(module)
    node = next(node for node in ast.parse(source).body if getattr(node, "name", None) == name)
    start = min([node.lineno] + [decorator.lineno for decorator in node.decorator_list])
    definition = "\n".join(source.splitlines()[start - 1:node.end_lineno])
    if definition.count(original) != 1:
        raise ValueError(f"Check the candidate against the current {module.__name__}.{name}")
    namespace = vars(module).copy()
    exec(definition.replace(original, replacement), namespace)
    return namespace[name]


def measure(name, before, after, number, variant=nullcontext):
    expected = before()
    with variant():
        assert after() == expected, name
    timings = [[], []]
    for pair in range(10):
        for side in ((0, 1) if pair % 2 == 0 else (1, 0)):
            fn = (before, after)[side]
            with (variant() if side else nullcontext()):
                fn()
                timings[side].append(Timer(fn).timeit(number) * 1e6 / number)
    old, new = timings
    ratios = [b / a for a, b in zip(old, new)]
    print(f"{name:33} {median(old):9.1f} -> {median(new):9.1f} us "
          f"{median(ratios) - 1:+7.1%}  faster in {sum(r < 1 for r in ratios)}/10")


def main(src):
    sys.path.insert(0, str(src))
    from jinja2 import DictLoader, Environment, ext, filters
    from jinja2.visitor import NodeVisitor

    print(f"Python {sys.version.split()[0]}, MarkupSafe {version('MarkupSafe')}")
    source = (HERE / "orders.html").read_text()
    env = Environment(autoescape=True)

    @lru_cache(maxsize=128)
    def visitor_name(class_name):
        return f"visit_{class_name}"

    def get_visitor(self, node):
        return getattr(self, visitor_name(type(node).__name__), None)

    def compile_report():
        return env.compile(source)

    measure("compile orders, cache visit name", compile_report, compile_report, 35,
            lambda: patch.object(NodeVisitor, "get_visitor", get_visitor))

    for count in (4, 32):
        allowed = [f"ext{i}" for i in range(count)]
        names = {f"page{i}.{allowed[-1] if i % 2 else 'txt'}": "" for i in range(4000)}
        directory = Environment(loader=DictLoader(names))
        measure(f"list_templates, {count} extensions",
                lambda: directory.list_templates(allowed),
                lambda: directory.list_templates(set(allowed)), 20)

    allowed = ["html", "txt", "xml", "jinja"]
    catalog = {f"page{i}.{'jinja' if i % 2 else 'css'}": "Hello {{ name }}!" for i in range(500)}
    builder = Environment(loader=DictLoader(catalog))
    with TemporaryDirectory() as temp:
        output = Path(temp) / "templates.zip"

        def build(extensions):
            builder.compile_templates(output, extensions=extensions, zip="stored", ignore_errors=False)

        build(allowed)
        expected_zip = output.read_bytes()
        build(set(allowed))
        assert output.read_bytes() == expected_zip
        measure("compile_templates, 250 of 500",
                lambda: build(allowed), lambda: build(set(allowed)), 1)

    messages = "".join(
        "{# NOTE translator #}\n{{ gettext('Message %d') }}\n" % i for i in range(120)
    ).encode()
    lex_call = "list(environment.lex(environment.preprocess(source)))"
    extract = prototype(ext, "babel_extract", lex_call, f"{lex_call} if comment_tags else []")
    for tags in ([], ["NOTE"]):
        def run(extractor):
            return list(extractor(io.BytesIO(messages), ["gettext"], tags, {}))

        baseline = run(ext.babel_extract)
        assert len(baseline) == 120
        assert all(entry[3] == (["translator"] if tags else []) for entry in baseline)
        measure(f"babel_extract, comment_tags={tags}",
                lambda: run(ext.babel_extract), lambda: run(extract), 4)

    def title_with_generator(value):
        return "".join(
            item[0].upper() + item[1:].lower()
            for item in filters._word_beginning_split_re.split(filters.soft_str(value))
            if item
        )

    heading = "зАмОвЛЕННЯ — North-East (EU) " * 4
    measure("title, join over generator", lambda: filters.do_title(heading),
            lambda: title_with_generator(heading), 1500)

    groupby_filter = prototype(filters, "do_groupby", "await auto_to_list(values)", "list(values)")
    original = Environment(enable_async=True)
    candidate = Environment(enable_async=True)
    candidate.filters["groupby"] = groupby_filter
    group_template = "{% for k, vs in rows|groupby('city') %}{{ k }}={{ vs|length }};{% endfor %}"
    template_a, template_b = [e.from_string(group_template) for e in (original, candidate)]
    rows = [{"city": f"city{i % 25}"} for i in range(1000)]

    async def stream_rows():
        for row in rows:
            yield row

    loop = asyncio.new_event_loop()
    try:
        assert loop.run_until_complete(filters.do_groupby(original, stream_rows(), "city")) == (
            loop.run_until_complete(groupby_filter(candidate, stream_rows(), "city"))
        )
        measure("render_async, groupby 1000 rows",
                lambda: loop.run_until_complete(template_a.render_async(rows=stream_rows())),
                lambda: loop.run_until_complete(template_b.render_async(rows=stream_rows())), 20)
    finally:
        loop.close()


if __name__ == "__main__":
    # The prototypes below edit the historical functions in memory.
    with TemporaryDirectory() as temp:
        archive = Path(temp) / "jinja.tar"
        subprocess.run(["git", "-C", HERE.parent, "archive",
                        "-o", archive, "a4d1f31", "src"], check=True)
        with tarfile.open(archive) as files:
            files.extractall(temp, filter="data")
        main(Path(temp) / "src")
