"""Compare observable Unicode subclass and MarkupSafe behavior across builds."""

import gc
import json
from pathlib import Path
import pickle
import sys
import weakref


class Text(str):
    pass


class Source(str):
    def __str__(self):
        return "custom conversion"


def snapshot(text):
    value = Text(text)
    value.tag = "kept"
    restored = pickle.loads(pickle.dumps(value))
    equal_key = {value: 1}[text] == 1
    assert type(restored) is Text and value is not Text(text)
    ref = weakref.ref(value)
    result = (len(value), str(value), value.encode("utf-8", "surrogatepass").hex(),
              restored.tag, str(restored), hash(value) == hash(text), equal_key,
              value.__sizeof__())
    del value
    gc.collect()
    assert ref() is None
    return result


def main(packages):
    sys.path.insert(0, str(packages))
    from markupsafe import Markup, escape

    class Html:
        def __html__(self):
            return "<b>from hook</b>"

        def __str__(self):
            raise AssertionError("HTML hook should run first")

    class Broken:
        def __str__(self):
            raise ValueError("conversion failed")

    error_calls = [lambda: str.__new__(dict, "x"),
                   lambda: Text("x", "ascii"),
                   lambda: str.__new__(Text, object="a", surprise=True),
                   lambda: Text(b"\xff", "utf-8"),
                   lambda: Markup(Broken())]
    errors = []
    for call in error_calls:
        try:
            call()
        except (TypeError, ValueError) as err:
            errors.append((type(err).__name__, str(err)))
        else:
            raise AssertionError("expected an exception")

    strings = ["", "ab\x00cd", "é", "漢", "🙂", "\ud800", "Ω" * 1000]
    cases = [snapshot(t) for t in strings]
    values = [Markup(Html()), Markup(Source("input")), escape("<tag>"),
              Markup(object=b"\xff", encoding="utf8", errors="replace"),
              Markup("<b>") + "<a>", Text(object=Source("input"))]
    assert all(type(v) is Markup for v in values[:-1])
    assert values == ["<b>from hook</b>", "custom conversion", "&lt;tag&gt;",
                      "�", "<b>&lt;a&gt;", "custom conversion"]
    print(json.dumps({"strings": cases, "values": values, "errors": errors},
                     ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
