# AttributeError message construction

The 100-order Jinja2 report reads five dictionary fields per order. On a miss Jinja calls two-argument `getattr`, catches `AttributeError` and reads the key. This fork already fills the exception’s lookup context directly. The new CPython change targets the preceding step that builds the standard message. Both benchmark builds use the original Jinja lookup wrapper.

For an immutable type with an ASCII type-name prefix and an ASCII attribute, the default read-miss path sizes the complete message, allocates one Unicode buffer and copies the type, literal text and attribute directly into it. The 100-byte limit on the displayed type name is preserved. The general formatter handles mutable types, non-ASCII input and the size-overflow fallback. Exception creation and attachment of the lookup context use the existing machinery. [CPython implementation](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/object.c)

![Attribute misses and Jinja2 report times on the same Apple M4](comparison.png)

## Jinja2 report

| Workload | Before (µs) | After (µs) | Paired time change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Render compiled template | 252.08 | 219.77 | -13.20% | -13.54% to -12.34% |
| Compile and render | 979.02 | 948.29 | -3.55% | -4.07% to -2.49% |

An independent repeat tripled the timed calls per worker. [First run](samples.json) · [Repeat](repeat.json)

| Workload | Before (µs) | After (µs) | Paired time change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| Render compiled template | 252.99 | 220.31 | -13.15% | -14.01% to -12.01% |
| Compile and render | 986.58 | 953.30 | -2.80% | -3.60% to -2.50% |

## Lookup controls

Each measurement covers 500 calls. The first row catches the same missing field names in the same order as the Jinja report. The heap-type control uses the general formatter. The optional lookup and existing-method controls take paths that do not raise an exception. Small shifts on those controls can also reflect build layout and run variability.

| Workload | Before (µs) | After (µs) | Paired time change | Median interval |
| --- | ---: | ---: | ---: | ---: |
| dict · missing field | 85.56 | 55.26 | -35.84% | -37.28% to -34.95% |
| User class · missing field | 86.70 | 85.74 | -2.43% | -3.26% to -0.72% |
| dict · missing field with default | 10.81 | 10.71 | -0.74% | -1.19% to +0.33% |
| dict · existing method | 11.98 | 11.87 | -0.50% | -1.52% to +0.05% |

## Exception behavior

Thirty observations matched byte for byte on the previous release executable, the patched release executable and a patched free-threaded debug build with its GIL disabled. The comparison covers the type, message, arguments, lookup name, object identity, implicit chaining, traceback frames, suggestions for misspellings and exceptions raised by a descriptor with pre-existing context. It includes empty, quoted, embedded-NUL, long and non-ASCII names. For an unpaired surrogate the existing suggestion renderer can itself raise a Unicode encoding error; that outcome matched too. [Differential check](check.py)

Regression tests additionally check that formatting a string subclass does not call its string conversion and that the 100-byte type-name cutoff retains the original behavior at multibyte boundaries. The nine release test modules covering exceptions, traceback, descriptors, builtins, classes and C API behavior passed (1,008 tests run, 23 skips reported). The free-threaded debug build passed 25 focused tests. [Regression tests](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Lib/test/test_exceptions.py)

## Reproduce

Use the CPython 3.15.3 source and four benchmark patches from the [previous range experiment](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/benchmarks/core-types/list-comprehension/deferred/growth-fix/range/README.md) for the baseline. Build the candidate from the same sources with the change to `Objects/object.c` in this revision. The earlier list/range experiments were enabled on both sides to match the previous Jinja workload. Both release executables used Clang 21 on Apple M4 with the GIL and no PGO. Workers shared Jinja2 3.1.6, MarkupSafe 3.0.4 and its native extension. Every worker checked the original 13,829-byte HTML digest. [Original workload](../compare.py) · [Runner](measure.py)

```sh
python3 measure.py --packages "$packages" --out samples.json "$baseline" "$candidate"
python3 measure.py --packages "$packages" --repeat --out repeat.json "$baseline" "$candidate"
"$baseline" -I -B check.py > before.json
"$candidate" -I -B check.py > after.json
cmp before.json after.json
```

Each series uses 20 ABBA/BAAB blocks of fresh workers. Imports, template file I/O and order preparation are outside the timers. Hash seeds vary by block. An empty bytecode-cache prefix and disabled writes isolate compilation. Workers warm the cases before timing 200 cached renders and 40 compile-and-render calls (600 and 120 in the repeat). Time columns are medians of the two-observation geometric means within blocks. Percent changes use paired time ratios and their distribution-free intervals with at least 95% nominal coverage.
