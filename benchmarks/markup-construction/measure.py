"""Compare the 100-order report and construction from its 401 escaped strings."""

from pathlib import Path
import runpy
import timeit
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
runner = runpy.run_path(str(HERE.parent / "attribute-message/measure.py"))
report = runner["REPORT"]


def worker(packages, reverse, repeat):
    if repeat:
        for name in report["REPEATS"]:
            report["REPEATS"][name] *= 3
    data = report["worker"](packages, reverse)

    import markupsafe
    _, cached = report["make_workload"]()
    html = cached()
    texts = []
    escape_inner = markupsafe._escape_inner

    def capture(x):
        text = escape_inner(x)
        texts.append(text)
        return text

    with patch.object(markupsafe, "_escape_inner", capture):
        assert cached() == html
    assert len(texts) == 401 and all(type(x) is str for x in texts)
    texts = tuple(texts)

    class Plain(str):
        __slots__ = ()

    cases = {"markup": "Markup(text)"}
    if not repeat:
        cases.update(plain="Plain(text)", base_new="base_new(Plain, text)",
                     exact_str="str(text)", int_new="int_new(int, '7')")
    ns = {"texts": texts, "Markup": markupsafe.Markup, "Plain": Plain,
          "base_new": str.__new__, "int_new": int.__new__}
    for key in reversed(cases) if reverse else cases:
        timer = timeit.Timer("for text in texts:\n    " + cases[key], globals=ns)
        timer.timeit(30)
        loops = 600 if repeat else 400
        data["us"][key] = timer.timeit(loops) * 1e6 / loops
    return data


if __name__ == "__main__":
    runner["main"](worker_fn=worker, worker_script=__file__, description=__doc__)
