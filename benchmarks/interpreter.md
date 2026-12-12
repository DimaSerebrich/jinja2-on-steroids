# Jinja2 order report

The latest comparison measures the cost of constructing 401 Markup objects and rendering the full report. [Markup construction](markup-construction/README.md) · [AttributeError timings and compatibility checks](attribute-message/README.md)

## Upstream comparison

Stock CPython 3.15.3 and the fork at `36ff718` rendered the same 100-order report with Jinja2 3.1.6 and MarkupSafe 3.0.4. This direct comparison includes the attribute-lookup and integer-conversion patches. Both release executables used matching build options, the same native MarkupSafe extension and the 20-block protocol described below. All workers produced the same 13,829-byte HTML output. [Paired samples and executable hashes](upstream-vs-36ff718.json)

| Work per page | CPython 3.15.3 | Fork | Paired time change | Interval for the median |
| --- | ---: | ---: | ---: | ---: |
| Render compiled template | 275.85 µs | 251.65 µs | -8.81% | -9.44% to -8.35% |
| Compile and render | 997.01 µs | 971.20 µs | -2.49% | -2.89% to -1.59% |

## Escaping the order report

![Before and after timings for converting the report’s integers, escaping its 401 values and rendering the full page twice.](escape/comparison.png)

Rendering the compiled template took **1.01% less time** than the previous fork with the attribute-lookup patch. A second run measured **1.45% less time**. For a fresh environment and template on every page, both intervals include zero.

The original 18.4% was the self time of MarkupSafe’s Python `escape` function. On the fork with faster attribute lookup, the wrapper accounted for 19.4% of profiled render time and the native `_escape_inner` helper accounted for 3.1%. [Profile before this patch](attribute-lookup/profile-after.json)

Each page passes `escape` 200 strings and 201 integers. Each order ID appears twice, followed by the final order count. MarkupSafe calls `str(value)` for the integers before passing their text to its native HTML escaper. CPython now writes the decimal digits of a compact integer into a small stack buffer and creates the result string directly. That saves a temporary Python integer allocation on each conversion.

| Work per report | Previous fork | Patched fork | Time change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Convert 201 integers to strings | 8.07 µs | 5.17 µs | -36.00% | -37.04% to -34.72% |
| Escape all 401 values | 88.53 µs | 85.92 µs | -3.05% | -4.63% to -1.65% |
| Render compiled template | 255.75 µs | 253.45 µs | -1.01% | -1.68% to -0.27% |
| Compile and render | 985.31 µs | 982.00 µs | -0.33% | -2.03% to +1.39% |
| Render compiled template · repeat | 259.46 µs | 256.16 µs | -1.45% | -1.97% to -0.53% |
| Compile and render · repeat | 1,006.19 µs | 1,003.57 µs | -0.46% | -1.38% to +1.89% |

The baseline is the published fork at `dd57856`, including the earlier `AttributeError` optimization. Each run used 20 balanced four-process blocks without a profiler. The isolated measurements replay the exact arguments captured during one render, in their original order. They include the loop over those arguments. Both full-report runs used the same template, packages, and native MarkupSafe extension. All workers produced the same 13,829 bytes of HTML as the original report, verified by SHA-256. [Isolated samples](escape/replay.json) · [First report run](escape/samples.json) · [Second report run](escape/repeat.json)

<details>
<summary>Reproduce the escape and full-report timings</summary>

Use the package directory from the Jinja2 installation instructions below. Run each command with the same two release builds.

```sh
python3 benchmarks/compare.py --baseline-label previous_fork /path/to/previous-fork/python /path/to/patched/python --packages ./build/jinja-packages --escape-only --output ./build/escape-replay.json
python3 benchmarks/compare.py --baseline-label previous_fork /path/to/previous-fork/python /path/to/patched/python --packages ./build/jinja-packages --output ./build/escape-report.json
```

</details>

## Attribute lookup profile and follow-up

![Jinja2 report timing after optimizing AttributeError, compared with the previous fork and upstream.](attribute-lookup/comparison.png)

Jinja evaluates `order.id`, `order.customer`, `order.paid` and `order.cents` by trying attribute access on each dictionary before reading its key. The template reads `order.id` twice, giving 500 attribute misses per page. In a profile of 200 renders on the previous fork, MarkupSafe’s `escape` accounted for 18.4% of self time, the template body 17.5%, and built-in `getattr` 14.4%. Jinja’s lookup wrapper accounted for a further 11.1% of self time. Compiling a fresh template also brought in Python compilation and Jinja syntax-tree traversal. [Baseline profile](attribute-lookup/profile-before.json)

The CPython patch skips keyword parsing when constructing an `AttributeError` without keywords. For the exact built-in exception, CPython can fill the empty `name` and `obj` fields directly while retaining the original exception. Subclass setters still run. Built-in `getattr` took 22.43 ms before and 17.31 ms after for the same 100,000 calls under `cProfile`. [Patched profile](attribute-lookup/profile-after.json)

| Reference build | Work per page | Before | Patched fork | Paired time change | Interval for the median |
| --- | --- | ---: | ---: | ---: | ---: |
| Previous fork | Render compiled | 280.37 µs | 258.30 µs | -7.88% | -8.53% to -6.38% |
| Previous fork | Compile and render | 1,021.57 µs | 1,003.82 µs | -1.73% | -2.73% to -1.46% |
| Upstream 3.15.3 | Render compiled | 277.55 µs | 256.05 µs | -7.65% | -8.27% to -7.30% |
| Upstream 3.15.3 | Compile and render | 1,016.51 µs | 998.27 µs | -2.11% | -3.16% to -1.15% |

The unprofiled comparisons used the original template, 100 orders, wheels, warmup, timed repetitions and 20 balanced four-process blocks per comparison. The previous fork (`020380f`) and the patched fork (`c061bbb`) were rebuilt together with matching release flags. The upstream comparison used the archived `v3.15.3` executable. All workers produced the original HTML digest. [Previous fork samples](attribute-lookup/previous-fork.json) · [Upstream samples](attribute-lookup/upstream.json)

<details>
<summary>Repeat the profile and patched-fork comparison</summary>

Use the dependency directory from the installation instructions below. Each profile records the 20 functions with the most self time for 200 cached renders and 50 compile-and-render calls. Run the timing comparison separately with the profiler disabled.

```sh
/path/to/patched/python benchmarks/profile_report.py --packages ./build/jinja-packages --output ./build/profile.json
python3 benchmarks/compare.py --baseline-label previous_fork /path/to/previous-fork/python /path/to/patched/python --packages ./build/jinja-packages --output ./build/jinja-follow-up.json
```

</details>

## Initial comparison

![Upstream and fork timings for compiling and rendering a Jinja2 report and reusing its compiled template.](comparison.png)

**The initial comparison showed no measurable speedup.** Both paired time intervals include zero. The application renders a 100-row order table with HTML escaping, payment status and formatted amounts. Both interpreters produced the same 13,829 bytes. The upstream executable was built from CPython `v3.15.3` (`3c3c05e`). The fork includes all core patches through `6f290e4`. Both are arm64 release builds from the same configuration on Apple M4 with Clang 21, `-O3`, and PGO disabled. They shared the upstream Python standard library and the same installed Jinja2 3.1.6 and native MarkupSafe 3.0.4 wheels. [Jinja2 on PyPI](https://pypi.org/project/Jinja2/3.1.6/)

| Work per page | Upstream | Fork | Paired time change | Interval for the median |
| --- | ---: | ---: | ---: | ---: |
| Compile and render | 1,010.77 µs | 1,011.66 µs | -0.08% | -1.14% to +2.58% |
| Render compiled template | 276.48 µs | 277.41 µs | +0.35% | -0.22% to +0.70% |

The first case creates a Jinja environment, compiles the template and renders one page on each timed call. The second renders the same page using an already compiled template. Imports, process startup, reading the template file and preparing the input data are outside both timers. [Template](orders.html) · [Workload and runner](compare.py) · [Raw samples and output digest](samples.json)

<details>
<summary>Repeat the Jinja2 comparison</summary>

Use the two release executables for the same Python version and ABI. From the fork root, install the dependencies once with a pip-enabled environment for that ABI, then pass their common installation directory to the runner.

```sh
python3.15 -m pip install --target ./build/jinja-packages --only-binary=:all: -r benchmarks/requirements.txt
python3 benchmarks/compare.py /path/to/upstream/python /path/to/fork/python --packages ./build/jinja-packages --output ./build/jinja-samples.json
```

Each of 20 blocks runs four fresh processes, alternating ABBA and BAAB build order. The hash seed is fixed within a block and varies across blocks. Each process warms both cases and times 40 compile-and-render calls and 200 cached-template renders. The time columns show the median block times (geometric means of each build’s two observations). The paired change uses the median fork/upstream ratio within blocks. The interval uses the 6th and 15th ordered block ratios out of 20, giving at least 95% nominal coverage for independent blocks.

</details>
