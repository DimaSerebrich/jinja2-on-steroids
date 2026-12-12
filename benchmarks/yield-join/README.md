# Yielding and joining a Jinja2 order report

The 100-order report yields 1,104 fragments (703 plain strings and 401 Markup objects). Jinja passes the template generator to the empty-string join operation. CPython consumes the iterator into a temporary list, determines the output length and character width, then copies the strings into the result. All four configurations produced the original 13,829-byte HTML document with the same SHA-256 digest. [Original workload](../compare.py) · [Template](../orders.html)

## Where the time goes

| Baseline measurement | Time per page | What the timer includes |
| --- | ---: | --- |
| Yield and consume fragments from the real template body | 13.45 µs difference (95% interval 10.49–17.63 µs) | Evaluate the generated template with and without passing its values through a generator to a C consumer. |
| Yield the same precomputed fragments | 12.15 µs difference (11.93–12.59 µs) | Drain a Python replay generator and subtract the time to drain a tuple iterator. |
| Join a tuple of those fragments | 4.75 µs | Determine the size and encoding, allocate the string and copy its contents. |
| Join a generator replaying those fragments | 20.81 µs | Iterate, materialize temporary references, join and release the temporary collection. |

The real-template estimate compares two ways of executing Jinja’s generated Python. In one, a zero-length deque consumes the root generator. In the other, each yield expression is evaluated and its value discarded inside the root function. Both execute the dynamic lookups, escaping and formatting. The difference includes yielding, resuming, passing references to the consumer and any literal expressions the compiler can elide in the discard version. It is about 5% of one cached render. The tuple-join measurement is about 2%. The rows overlap and use different consumers. [Real-template diagnostic](dispatch.py) · [Paired observations](dispatch.json)

## CPython changes

- The generator patch inlines the internal send helpers at their call sites. On plain iteration the compiler can specialize the path for a null argument and push the interpreter’s existing None stack reference. [Generator patch](generator.patch)
- For an empty separator, the Unicode join patch counts a leading sequence of ASCII strings, including string subclasses. An entirely ASCII input can then be copied directly into one ASCII output. A mixed input continues the ordinary width and type checks at the first other item. [Unicode join patch](join.patch)

| Time per page (µs) | Previous fork | Generator only | Join only | Both | Both vs previous |
| --- | ---: | ---: | ---: | ---: | ---: |
| Render compiled template | 261.93 | 259.47 | 255.74 | 257.25 | −1.71% (−4.22% to −0.17%) |
| Compile and render | 1,025.36 | 1,015.54 | 1,021.32 | 1,015.41 | −1.11% (−5.04% to +0.29%) |
| Yield precomputed fragments to a C consumer | 13.38 | 12.46 | 13.15 | 12.66 | −5.60% (−8.16% to −4.63%) |
| Join precomputed tuple | 4.75 | 4.67 | 4.03 | 4.11 | −14.11% (−17.08% to −11.30%) |
| Join replay generator | 20.81 | 19.94 | 19.78 | 19.17 | −7.28% (−8.72% to −6.25%) |

## Independent full-report repeat

| Time per page (µs) | Previous fork | Both patches | Paired change |
| --- | ---: | ---: | ---: |
| Render compiled template | 259.47 | 260.85 | +1.13% (-4.03% to +3.00%) |
| Compile and render | 1,020.22 | 1,030.11 | -0.61% (-3.02% to +2.24%) |

The two patches reduced the time spent yielding and joining the recorded fragments. The small full-page improvement in the four-build run did not repeat. The second interval spans both a speedup and a slowdown. Compiling a fresh template showed no clear change in either run. [Repeat samples](repeat.json)

## Reproduce

Use the same Apple M4 release-build setup as the preceding [range experiment](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/benchmarks/core-types/list-comprehension/deferred/growth-fix/range/README.md). Its CPython 3.15.3 executable is the baseline. Build three variants from those sources with the same configuration, applying the generator patch, the join patch and both patches respectively. The runner enables the preceding list and range experiments in all four modes. Use a common installation of Jinja2 3.1.6 and MarkupSafe 3.0.4 with its native extension. [Dependencies](../requirements.txt)

```sh
python3 measure.py --packages "$packages" --out samples.json "$baseline" "$generator" "$join" "$both"
python3 dispatch.py --packages "$packages" "$baseline" --out dispatch.json
python3 measure.py --confirm --packages "$packages" --out repeat.json "$baseline" "$both"
```

The four-build run used all 24 permutations, each mirrored within its block. Each worker warmed the workloads, rendered the compiled template 200 times and compiled and rendered 40 pages. Hash seeds changed across blocks. Bytecode caches, setup and profiling were excluded from the timings. The independent two-build repeat used 24 ABBA/BAAB blocks, 600 cached renders and 120 compile-and-render calls per worker. Times are medians of the within-block geometric means. Changes use the median paired time ratio and distribution-free intervals with at least 95% nominal coverage. The eight CPython test modules covering generators, coroutines, monitoring, strings and the Unicode C API passed (611 tests run, six skipped). [Measurements](samples.json) · [Runner](measure.py)
