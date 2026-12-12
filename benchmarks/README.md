# Jinja2 on Steroids benchmarks

The upstream comparison measures template compilation, rendering and directory builds on Jinja2 3.1.6 and the full fork. The JSON records each process's timings in microseconds, the Python and MarkupSafe versions and the SHA-256 digests of both packages' source code. [Results at a glance](../README.md) · [40 paired measurements](upstream-vs-fork.json) · [Benchmark runner](remaining/measure.py)

## Library changes

| Comparison | Results |
| --- | --- |
| Dictionary field lookups in the order report, first fork revision against Jinja2 3.1.6 | [20 blocks measuring compile-and-render and rendering alone](library-fork.json) |
| Successive changes to `visit_Template`, `optimizeconst` and `Lexer.tokeniter` | [Methodology and tables](optimization-candidates.md) · [Tree traversal](visit-template/samples.json) · [Node comparison](optimizeconst/samples.json) · [Node comparison repeat](optimizeconst/repeat.json) · [Lexer](tokeniter/samples.json) · [Lexer repeat](tokeniter/repeat.json) |
| Loops, parser, visitor cache, macro parameters, filename extension filtering, Babel, async `groupby` and directory builds | [Results by function](remaining/README.md) · [First run](remaining/samples.json) · [Repeat](remaining/repeat.json) |
| Combined effect of all changes after the first three | [40 process pairs](remaining/combined.json) |
| Full and incremental builds of 500 files on the final fork | [First build, unchanged rebuild and one edit](remaining/incremental.json) |
| Initial review against ten Python optimization rules | [Candidates and controls (in Ukrainian)](optimization-candidates.md#%D0%B0%D1%83%D0%B4%D0%B8%D1%82-%D0%B7%D0%B0-%D0%B4%D0%B5%D1%81%D1%8F%D1%82%D1%8C%D0%BC%D0%B0-%D0%BF%D1%80%D0%B0%D0%B2%D0%B8%D0%BB%D0%B0%D0%BC%D0%B8-%D0%B7%D1%96-%D1%81%D1%82%D0%B0%D1%82%D1%82%D1%96) · [Runner](article_rules.py) · [Control run](article-rules.txt) |

## Reproduce the upstream comparison

Run these commands from the repository root with CPython 3.12.9. The two processes in each pair share a `PYTHONHASHSEED`, and run order alternates between pairs. The runner checks the rendered HTML against its reference SHA-256 digest. For directory builds it compares a digest of the names and contents of all 500 generated modules. The `--output` option writes fresh measurements to the specified file.

```sh
lab=$(mktemp -d)
python3.12 -m venv "$lab/venv"
py="$lab/venv/bin/python"
"$py" -m pip install MarkupSafe==3.0.2
git archive 3.1.6 src | tar -x -C "$lab"
"$py" -B benchmarks/remaining/measure.py "$lab/src" src \
    --group combined --pairs 40 --output "$lab/upstream-vs-fork.json"
```

To isolate changes after the first three, apply the included patch to reconstruct that baseline. To compare full and incremental builds on the same code, pass the same `src` directory twice. The runner enables caching for one side of the comparison. [Commands for both comparisons](remaining/README.md#reproduction)

## Interpreter benchmarks using the same report

These experiments varied the CPython build while keeping the Python packages the same. The archive includes profiles, charts and repeat runs, including experiments where a full-report speedup did not repeat.

| Experiment | Measurements and profiles |
| --- | --- |
| CPython versions, attribute lookup and HTML escaping | [Report, charts and all runs](interpreter.md) · [Initial run](samples.json) · [Upstream comparison](upstream-vs-36ff718.json) · [Lookup profiles](attribute-lookup/) · [Escaping](escape/) |
| Building an `AttributeError` message | [Report and repeat runs](attribute-message/README.md) |
| Constructing `Markup` objects | [Report, controls and repeat](markup-construction/README.md) |
| The template generator and `str.join` | [Timing breakdown, both runs and CPython patches](yield-join/README.md) |
| Compilation and rendering call stacks | [Call trees, bytecode, JSON profiles and native stacks](call-stack/README.md) |
