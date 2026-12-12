# Jinja2 on Steroids

On an HTML report for 100 orders, this fork of Jinja2 3.1.6 took **14.0% less time to compile** the template and **39.9% less time to render** it than upstream Jinja2 3.1.6. Both ran on CPython 3.12.9 with MarkupSafe 3.0.2. The report reads five dictionary fields per order and escapes the output for HTML. [Template](benchmarks/orders.html) · [Raw measurements](benchmarks/upstream-vs-fork.json)

| Operation | Jinja2 3.1.6 | This fork | Paired time change (95% interval) |
| --- | ---: | ---: | ---: |
| Compile the report from source | 584.2 µs | 502.8 µs | −14.04% [−14.56%, −13.23%] |
| Render the compiled report | 222.2 µs | 133.3 µs | −39.93% [−40.37%, −39.49%] |
| Compile 500 small templates to a directory | 63.5 ms | 60.0 ms | −5.96% [−6.75%, −4.84%] |

Each row covers 40 pairs of fresh processes, with the run order alternating between pairs. Both versions produced identical HTML and 500 byte-for-byte identical Python modules. The gains depend on how much time a template spends on dictionary lookups, escaping and compilation. [Methodology and benchmark results](benchmarks/README.md)

## Installation

```sh
python -m pip install "git+https://github.com/DimaSerebrich/jinja2-on-steroids.git@codex/jinja2-3.1.6"
```

To install from a local checkout, run `python -m pip install .`. Import the package as `jinja2`.

## Incremental directory builds

```python
from jinja2 import Environment, FileSystemLoader

env = Environment(loader=FileSystemLoader("templates"))
env.compile_templates("build/templates", zip=None, incremental_key="release-1")
```

For 500 small templates, creating the cache took **93.7 ms**, compared with **60.0 ms** for a full build on the same fork. With the cache in place, rebuilding took **29.8 ms** with no edits and **30.0 ms** after editing one template. The corresponding full builds took **52.2 ms** and **51.8 ms**. Both incremental rebuilds saved about **43%**. [20 paired measurements](benchmarks/remaining/incremental.json)

Use a dedicated output directory. The compiler detects template edits automatically. Change the key when custom filters, tests, policies or external data affect compilation. [Cache behavior and recovery after an interrupted build](benchmarks/remaining/README.md)

## What changed

- **Rendering.** Expressions such as `order.customer` resolve keys faster on plain dictionaries. Dictionary attributes such as `items` retain their usual precedence. Simple loops skip allocating an empty context dictionary on each iteration.
- **Compilation.** The lexer handles line endings faster. The parser and code generator make fewer passes over the template tree, and the optimizer skips structural comparisons of a node with itself. [Measurements by change](benchmarks/optimization-candidates.md)
- **Translation and async templates.** Extracting 120 Babel messages without comment tags took about 26% less time. Rendering 1,000 rows with the async `groupby` filter took about 16% less time. [Measurements and controls](benchmarks/remaining/README.md)

## Jinja

Jinja is a fast, expressive, extensible templating engine. Special
placeholders in the template allow writing code similar to Python
syntax. Then the template is passed data to render the final document.

It includes:

-   Template inheritance and inclusion.
-   Define and import macros within templates.
-   HTML templates can use autoescaping to prevent XSS from untrusted
    user input.
-   A sandboxed environment can safely render untrusted templates.
-   AsyncIO support for generating templates and calling async
    functions.
-   I18N support with Babel.
-   Templates are compiled to optimized Python code just-in-time and
    cached, or can be compiled ahead-of-time.
-   Exceptions point to the correct line in templates to make debugging
    easier.
-   Extensible filters, tests, functions, and even syntax.

Jinja's philosophy is that while application logic belongs in Python if
possible, it shouldn't make the template designer's job difficult by
restricting functionality too much.


## In A Nutshell

```jinja
{% extends "base.html" %}
{% block title %}Members{% endblock %}
{% block content %}
  <ul>
  {% for user in users %}
    <li><a href="{{ user.url }}">{{ user.username }}</a></li>
  {% endfor %}
  </ul>
{% endblock %}
```

## Donate

The Pallets organization develops and supports Jinja and other popular
packages. In order to grow the community of contributors and users, and
allow the maintainers to devote more time to the projects, [please
donate today][].

[please donate today]: https://palletsprojects.com/donate

## Contributing

See our [detailed contributing documentation][contrib] for many ways to
contribute, including reporting issues, requesting features, asking or answering
questions, and making PRs.

[contrib]: https://palletsprojects.com/contributing/
