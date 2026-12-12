"""Print observable exception details for comparison across the two builds."""

import json
import traceback


def lookup(obj, name):
    return getattr(obj, name)


def method(obj, name):
    return obj.itemz()


def snapshot(call, obj, name):
    try:
        raise ValueError("outer")
    except ValueError as outer:
        try:
            call(obj, name)
        except AttributeError as err:
            frames = traceback.extract_tb(err.__traceback__)
            assert err.__context__ is outer and err.__cause__ is None
            try:
                display = traceback.format_exception_only(err)
            except UnicodeEncodeError as display_error:
                # The suggestion renderer can reject an unpaired surrogate.
                display = {"error": type(display_error).__name__, "args": display_error.args}
            return {"type": type(err).__name__, "args": err.args, "str": str(err),
                    "name": err.name, "same_object": err.obj is obj,
                    "traceback": [(f.name, f.lineno) for f in frames],
                    "display": display}
    raise AssertionError("missing exception")


class Descriptor:
    @property
    def itemz(self):
        raise AttributeError("property raised", name="inner", obj="descriptor")


def main():
    observations = []
    for obj in ({}, [], object(), type("Å" * 51, (), {})()):
        for key in ("itemz", "", "a'b", "x\x00y", "𝄞", "\ud800", "x" * 1024):
            observations.append(snapshot(lookup, obj, key))
    for obj in ({}, Descriptor()):
        observations.append(snapshot(method, obj, "itemz"))
    sentinel = object()
    assert getattr({}, "items")() == {}.items()
    assert getattr({}, "itemz", sentinel) is sentinel and not hasattr({}, "itemz")
    print(json.dumps(observations, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
