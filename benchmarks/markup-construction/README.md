# Constructing Markup from an existing string

The Jinja2 order report constructs 401 Markup objects per page. MarkupSafe’s Python constructor checks the HTML hook and delegates to `super().__new__(cls, text)`. For an exact built-in input string, the CPython wrapper now passes that string directly to the Unicode subtype constructor after its existing type and constructor-safety checks. This saves a temporary one-element argument tuple and its parsing. The Unicode constructor also handles an exact string with no decoding options directly, keeping the signal check normally performed by `PyObject_Str`. The normal subtype allocator creates the instance and copies its characters, including the terminator. [Constructor dispatch](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/typeobject.c) · [Unicode implementation](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/unicodeobject.c)

![Timings for 401 Markup objects and a 100-order Jinja2 page in two paired runs.](comparison.png)

## Original 100-order report

The baseline is the exact release executable from the preceding AttributeError experiment. In each worker, we captured the 401 exact strings returned by the native HTML escaper during one render. The constructor replay uses those already-escaped values in their original order and includes discarding each result. The two full-page timers run the original, uninstrumented Jinja workload. All configurations produced the original 13,829 bytes of HTML, verified by SHA-256. [Baseline](../attribute-message/README.md) · [Original workload](../compare.py)

| Work per page | Before (µs) | After (µs) | Paired change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Markup(text) × 401 | 56.17 | 55.10 | -2.13% | -2.868% to -0.585% |
| Render compiled template | 220.75 | 216.55 | -2.10% | -2.588% to -1.407% |
| Compile and render | 952.09 | 947.63 | -0.88% | -1.380% to -0.003% |

The second series tripled the timed renders per worker. Both Markup construction and rendering a compiled template improved in both series. For a fresh compile on every page, the repeat interval crosses zero. [First run](samples.json) · [Independent repeat](repeat.json)

| Work per page | Before (µs) | After (µs) | Paired change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Markup(text) × 401 | 56.13 | 55.29 | -1.56% | -2.598% to -0.570% |
| Render compiled template | 219.59 | 215.21 | -1.86% | -2.697% to -0.925% |
| Compile and render | 953.76 | 948.06 | -0.65% | -1.114% to +0.234% |

## Constructor controls

`Plain` is a Python subclass of `str` with empty slots and an inherited constructor. The direct `str.__new__` control isolates the base constructor call used inside Markup. The other controls exercise the exact built-in `str` and an unrelated built-in constructor. All four timings include a Python loop and immediate release of its results.

| Work per page | Before (µs) | After (µs) | Paired change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Plain(text) × 401 | 23.07 | 22.40 | -3.19% | -4.336% to -1.697% |
| str.__new__(Plain, text) × 401 | 22.30 | 17.91 | -19.14% | -21.019% to -17.176% |
| str(text) × 401 | 4.50 | 4.43 | +0.05% | -4.079% to +1.265% |
| int.__new__(int, "7") × 401 | 14.03 | 14.02 | +0.07% | -1.341% to +1.260% |

## Compatibility and reproduction

The regression test checks derived classes, a cooperative `__new__`, slot assignment, `__init__`, direct base calls, customized input `__str__`, encodings and invalid classes. The differential check also covers the instance dictionary, weak references, pickling, hashing, UTF-8, lone surrogates, embedded NULs, exceptions and MarkupSafe’s `__html__` and escaping behavior. Outputs matched before and after in the release build and in a free-threaded debug build with its GIL disabled. Eight release test modules passed (1,720 tests run, 59 skipped), and five free-threaded debug test modules passed (452 tests run, seven skipped). [Regression test](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Lib/test/test_str.py) · [Differential check](check.py)

Compare release builds of CPython 3.15.3 with the same configuration. To reproduce the measured baseline, use the fork at `c1e7f4e` with the four [range-experiment patches](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/benchmarks/core-types/list-comprehension/deferred/growth-fix/range/README.md). Apply the core changes from this revision to the candidate only. Both runs enable the prior list/range experiment, just as in the preceding Jinja comparison. Share one installation of Jinja2 3.1.6 and MarkupSafe 3.0.4 and its native extension.

```sh
python3 measure.py --packages "$packages" --out samples.json "$baseline" "$candidate"
python3 measure.py --packages "$packages" --repeat --out repeat.json "$baseline" "$candidate"
"$baseline" -I -B check.py "$packages" > before.json
"$candidate" -I -B check.py "$packages" > after.json
cmp before.json after.json
```

Apple M4, Clang 21, release build with the GIL and without PGO. Each series used 20 mirrored ABBA/BAAB blocks of fresh workers, varying hash seeds and reversing case order across groups of two blocks. Imports, setup and template file I/O were outside the timers. The first run used 200 cached renders and 40 compile-and-render calls per worker, the repeat used 600 and 120 respectively. Time columns give the median within-block geometric means. Changes are medians of paired ratios with distribution-free intervals of at least 95% nominal coverage. [Runner](measure.py)
