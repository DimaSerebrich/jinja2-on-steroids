# How CPython compiles and renders a 100-order Jinja2 report

Formatting the default `AttributeError` message was the first candidate for an interpreter optimization. Each render attempts 500 attribute lookups that miss on built-in dictionaries. In 528 of 3,404 native render samples, CPython was in `PyUnicode_FromFormatV` while handling an attribute miss. That message-formatting path accounted for **15.5% of samples**. When a template is compiled for every render, tree traversal and compilation of the generated Python are also worth measuring.

## Profile data

| What the file records | Render a compiled template | Compile and render |
| --- | --- | --- |
| Observed Python and built-in call paths for one page, with entry counts in brackets | [33 paths](render-paths.txt) | [1,942 paths](compile-render-paths.txt) |
| Self time, cumulative time, call counts and direct callers | [200-page profile](render-profile.json) | [50-page profile](compile-render-profile.json) |
| Sampled native stacks for the interpreter, libraries and allocator | [3,404 samples, gzip](render-native.txt.gz) | [4,079 samples, gzip](compile-render-native.txt.gz) |

Names marked with `~` in the JSON profiles indicate built-in calls. The profiler assigns `self_ms` to the function itself. The `cumulative_ms` field includes descendants. Native sample percentages describe how often a call path was active. For example, about 95% of warm render samples contain `unicode_join → PySequence_Fast` because that call consumes the generator while the template executes. Timing the copy of the final HTML string requires a separate measurement.

## Rendering a compiled template

```text
Template.render
  Template.new_context → Context, ChainMap
  environment.concat → str.join
    PySequence_Fast → _PyList_Extend → list_extend_iter_lock_held
      gen_iternext → gen_send_ex → execute root bytecode
        resolve orders and the format and length filters once
        FOR_ITER_LIST over 100 dictionaries
          Environment.getattr → builtins.getattr → PyObject_GetAttr
            _PyObject_GenericGetAttrWithDict → PyErr_Format → PyUnicode_FromFormatV
            AttributeError handler → obj[attribute]
          branch on paid
          cents / 100 → do_format → soft_str → % operator → float formatting
          escape → check type / __html__ → convert numbers to str
            _escape_inner → Markup.__new__ → str.__new__
          YIELD_VALUE returns the next fragment to the consumer
    _PyUnicode_JoinArray → allocate the final string and copy the fragments
```

CPython executes the generator function that Jinja produces. Its warmed-up bytecode includes `FOR_ITER_LIST`, `LOAD_ATTR_METHOD_WITH_VALUES` and `CALL_PY_EXACT_ARGS`. The profiler recorded 1,105 entries to `root`, one for each of the 1,104 yielded fragments and one final entry when the generator finished. The output comprised 703 plain strings and 401 `Markup` objects. [Generated Python](generated-root.txt) · [Warm bytecode](bytecode.txt)

| Operation | Frequency per page | Measurement |
| --- | ---: | --- |
| Field lookup through `Environment.getattr` | 500 | Each order reads `id` twice and `customer`, `paid` and `cents` once. All five lookups resolve to dictionary keys. In 714 of 3,404 native samples (21.0%), generic attribute lookup was in `PyErr_Format` or one of its descendants. |
| `escape` | 401 | Replaying the calls for 201 integers and 200 strings in their original order took 83.38 µs. Native `escape_unicode` and its descendants appeared in 67 samples (2.0%). |
| `Markup(text)` | 401 | Wrapping already escaped text took 56.21 µs. This includes calling the class and its `__new__`, checking `__html__`, creating the string subclass instance and releasing it. This work is also part of the `escape` timing. |
| `hasattr` checks | 602 | Escaping integers accounts for 201 checks. The `Markup` constructor accounts for the other 401. |
| Amount formatting | 100 | Replaying `do_format("%.2f", cents / 100)` took 19.68 µs. The profiles contained 193 samples (5.7%) in `PyUnicode_Format` or its descendants. |
| Yielding fragments and joining the final string | 1,104 fragments, 1 result | An earlier experiment estimated 13.45 µs for passing fragments through the generator and 4.75 µs for joining a precomputed tuple. The full-page gain from the two patches did not repeat in the second run. [Yield and join experiment](../yield-join/README.md) |

Replays include the loop and the release of temporary results. Several rows measure overlapping work, so adding their times would count some operations twice. [Raw measurements](probes.json)

## Compiling and rendering

`Environment.from_string → Environment.compile` parses the Jinja template, generates Python source and calls the built-in `compile`. CPython runs its PEG parser, builds the Python AST and symbol table, and emits bytecode. `Template.from_code` executes the resulting code object and creates the template before rendering starts. The benchmark imports the libraries, reads the template from disk and prepares the 100 orders before starting the timer.

| Phase in a full call | Median µs per page | Work measured |
| --- | ---: | --- |
| Jinja `_parse` | 209.44 | Lexer, regular expressions, parser and template tree construction |
| Jinja `_generate` | 308.86 | Tree walks, identifier analysis and Python source generation |
| Jinja `_compile` | 183.59 | CPython compilation of the generated source into a code object |
| Remaining work, including rendering | 272.34 | Environment creation, template initialization, context setup and rendering |
| **Full call** | **973.45** | Median elapsed time with timers at the boundaries of the three phases |

Each phase has its own median. A full call for one page recorded 1,129 entries to `iter_fields`, 660 to `iter_child_nodes`, 189 to `NodeVisitor.visit` and 261 calls to `re.Pattern.match`. Generator entry counts include resumptions. [Full call tree](compile-render-paths.txt)

## Candidates for CPython optimization

1. **Formatting an attribute miss.** The first proposed experiment was to build the same default message for an exact built-in type with a simpler string operation. A related question was whether a second context check could be skipped once the generic handler had filled in `name` and `obj`. The CPython fork already had a faster path for populating those fields. Compatibility checks should cover `args`, `str(exc)`, `name`, `obj`, the traceback and custom descriptors. [Generic attribute lookup](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/object.c) · [Exception formatting](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Python/errors.c) · [Earlier optimization](../interpreter.md#attribute-lookup-profile-and-follow-up)
2. **Constructing a `str` subclass from an existing string.** Measure the class call, `tp_alloc` and the text copy separately using the report inputs. Then test a fast path for one positional string argument with no encoding or errors arguments, preserving subclass and custom `__new__` behavior. The 56.21 µs measurement covers the entire `Markup(text)` replay. Only part of that time is spent in the CPython code under consideration. [Unicode subclass construction](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/unicodeobject.c) · [Object calls](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/call.c)
3. **Fixed-precision number formatting.** Measure parsing `%.2f` separately from converting a `double` to decimal text. A simpler path for this common format would need to preserve rounding and the handling of negative zero, NaN and infinity. [Unicode % operator](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Objects/unicode_format.c) · [Decimal conversion](https://github.com/DimaSerebrich/python-on-steroids/blob/1fc2f1733ccc1d2779c3a6bfe88ac0ac1f31bf4a/Python/dtoa.c)
4. **Frequent template compilation.** Use the generated Python source as a standalone input to `compile` to compare the costs of PEG parsing and bytecode generation. A separate experiment could replay frequent `getattr` and `isinstance` calls with the same Jinja node types to measure tree traversal. These changes would primarily affect template creation. [Generated input](generated-root.txt) · [Native compile-and-render profile](compile-render-native.txt.gz)

**Attribute lookup control.** In a test process, the lookup used `getattr(obj, name, sentinel)` in place of `try/except AttributeError` and read the key on a miss. This preserved attribute-first lookup order. For an exact `dict`, CPython's three-argument lookup can avoid creating the exception. Both versions produced identical HTML. The median times per rendered page were 247.22 µs and 160.57 µs, a paired change of **−35.37%** (95% interval −35.80% to −34.69%). This experiment changed lookup in Jinja and included exception and traceback handling. Isolating the cost of interpreter message formatting requires a separate test. [Control experiment](probes.py)

## Benchmark setup

The runs used an Apple M4, a GIL-enabled CPython 3.15.3 fork at `209db1e`, the earlier experiment's build with `-X listcomp_range`, Jinja2 3.1.6 and MarkupSafe 3.0.4 with its native extension. The yield/join patches were evaluated separately. Each variant checked its output against the SHA-256 of the original 13,829-byte HTML.

Function profiling, native sampling and timing ran separately. `sys.setprofile` recorded call trees for one page of each kind, and `cProfile` collected profiles in a warmed-up process. For each native tree, `/usr/bin/sample` sampled the stack every 1 ms for five seconds while a separate process ran the workload. Compiler inlining affects which frames appear in the samples. The lookup control used 20 fresh processes, four measurements in mirrored order and 200 renders per measurement. The reported change is the median of paired time ratios, with a nonparametric interval based on order statistics. [Profile collector](collect.py) · [Timing probes](probes.py)

```sh
"$python" -B -S -P -X listcomp_range -X "pycache_prefix=$empty_cache" collect.py --packages "$packages" --out "$out"
"$python" -B -S -P probes.py --packages "$packages" --out "$out/probes.json"
```

To collect a native profile, run `collect.py` with `--sample-loop render` or `--sample-loop compile-render`. When it prints `ready`, capture the stack with `/usr/bin/sample PID 5 1 -file report.txt`, then stop the benchmark process.
