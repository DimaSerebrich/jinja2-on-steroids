# Jinja2 performance after the first three changes

Compiling the order report went from 541.6 to 502.3 µs. A full directory build of 500 small templates went from 62.4 to 60.8 ms. Both comparisons used fork revision `a4d1f31` with the `visit_Template`, `optimizeconst` and `Lexer.tokeniter` changes as their baseline. [Report template](../orders.html) · [40 process pairs](combined.json)

| All subsequent changes combined | Before | After | Paired time change | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Compile the report | 541.6 µs | 502.3 µs | −7.02% | −7.77% to −6.67% |
| Render the compiled report for 100 orders | 136.5 µs | 133.7 µs | −2.06% | −2.46% to −1.27% |
| Compile 500 templates to a directory | 62.4 ms | 60.8 ms | −2.88% | −3.86% to −2.19% |

## Incremental directory builds

```python
env.compile_templates("build/templates", zip=None, incremental_key="release-1")
```

This benchmark compares two build modes on the same revision. Each build uses a fresh `Environment` and `FileSystemLoader`. Each input file contains one short expression. A full build recompiles the entire directory. An incremental build reads the sources, verifies the generated modules and recompiles changed templates. The first incremental build includes the time to create the SQLite cache. [20 process pairs](incremental.json)

| State of the 500 input files | Full build | Incremental build | Paired time change | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| First build into an empty directory | 60.0 ms | 93.7 ms | +56.22% | +53.82% to +60.68% |
| Rebuild with no edits | 52.2 ms | 29.8 ms | −43.28% | −44.34% to −41.48% |
| Rebuild after editing one file | 51.8 ms | 30.0 ms | −43.31% | −43.83% to −41.94% |

The cache lives in `.jinja-build.sqlite3` in a dedicated output directory. Keep the same key for ordinary template edits. Change it when filter, test or extension implementations change, when policies or external compile-time data change, or when switching to another build with the same Jinja version. The cache fingerprint automatically includes the extension identifiers, delimiter syntax, boolean `autoescape` setting and other built-in settings. [API](../../src/jinja2/environment.py) · [Implementation](../../src/jinja2/_module_cache.py)

The build removes its own modules for deleted or excluded templates and restores missing or damaged files. It replaces each changed module atomically. If a write is interrupted, the directory can temporarily contain modules from two builds. The next run finishes publishing the cached modules. Tests cover concurrent builds, retries after a failure and byte-for-byte comparisons with a clean build. [Incremental build tests](../../tests/test_incremental_compile.py)

## Individual changes

Each row isolates the module that implements the change. Both runs used 12 process pairs. Percentages show the median paired change in elapsed time. [First run](samples.json) · [Repeat](repeat.json)

| Function | Workload | Run 1 | Run 2 |
| --- | --- | ---: | ---: |
| `CodeGenerator.visit_For` | Compile the report | −2.09% | −3.12% |
| `CodeGenerator.visit_For` | Render a simple loop over 1 item | −1.17% | +0.08% |
| `CodeGenerator.visit_For` | Render the same loop over 100 items | −4.10% | −3.39% |
| `CodeGenerator.visit_For` | Render the same loop over 1,000 items | −4.51% | −3.95% |
| `Parser.parse` | Bind the environment to an already parsed tree | −44.44% | −44.46% |
| `Parser.parse` | Parse a template with 160 substitutions | −2.83% | −3.24% |
| `NodeVisitor.get_visitor` | Compile the report with cached visitor method names | −4.10% | −3.24% |
| `Symbols.dump_param_targets` | Collect 12 parameters at the fifth nesting level | −81.06% | −81.11% |
| `Symbols.dump_param_targets` | Compile a template with nested macros | +1.78% | +0.16% |
| `Environment.list_templates` | Filter 4,000 filenames by 4 extensions | −7.34% | −6.89% |
| `Environment.list_templates` | Filter the same filenames by 32 extensions | −52.22% | −52.77% |
| `babel_extract` | Extract 120 messages without comment tags | −26.11% | −26.60% |
| `babel_extract` | Extract the same messages with a `NOTE` tag | −0.57% | −0.77% |
| Async `do_groupby` | Render 1,000 rows in 25 groups | −16.38% | −15.67% |

The 95% intervals included zero in both runs for the one-item loop, full compilation of nested macros and Babel extraction with a comment tag. The first run's interval also included zero for the effect of `visit_For` alone on report compilation.

Simple loops skip allocating a `_loop_vars` dictionary on every iteration. Loops with assignments or calls that may read the context retain the dictionary. The standard parser binds the environment by walking node fields directly. Parser subclasses and parsers with extensions still use `set_environment`, which honors custom traversal rules. [Compiler](../../src/jinja2/compiler.py) · [Parser](../../src/jinja2/parser.py) · [Extension tests](../../tests/test_ext.py)

The visitor caches up to 128 method names and looks up the method itself on every call. Filename filtering converts a plain list or tuple of strings to a set once. Babel skips its second lexer pass when the comment tag list is empty and only the standard i18n extension is active. Async `groupby` consumes its input asynchronously and collects each sorted, synchronous group with `list`. Macro parameter analysis scans the local symbol table once.

## Reproduction

The runs used CPython 3.12.9 and MarkupSafe 3.0.2. Each pair used fresh processes with the same `PYTHONHASHSEED`. The run order alternated between pairs. The tables show the median time for each variant. Percentages and intervals use the time ratios within pairs. The runner verifies the reference SHA-256 of the rendered HTML and checks that both variants produce the same names and contents for all 500 generated modules. [Benchmark runner](measure.py)

```sh
# From the repository root
bench=benchmarks/remaining
three_dir=$(mktemp -d)
git archive a4d1f31 src | tar -x -C "$three_dir"
patch -s -d "$three_dir" -p1 < "$bench/first-three.patch"
python3 -B "$bench/measure.py" "$three_dir/src" src
python3 -B "$bench/measure.py" "$three_dir/src" src --group combined --pairs 40
python3 -B "$bench/measure.py" src src --group directory --pairs 20
```
