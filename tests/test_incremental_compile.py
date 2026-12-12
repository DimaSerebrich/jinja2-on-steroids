import os
import py_compile
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from jinja2 import DictLoader
from jinja2 import Environment
from jinja2 import ModuleLoader
from jinja2 import TemplateSyntaxError
from jinja2.ext import Extension


def modules(directory):
    return {p.name: p.read_bytes() for p in directory.glob("tmpl_*.py")}


def test_incremental_configuration_and_selection(tmp_path):
    class ChangeText(Extension):
        def preprocess(self, source, name, filename=None):
            return source.replace("original", "changed")

    loader = DictLoader({"page.html": "original\n", "page.txt": "text"})
    env = Environment(loader=loader)
    with pytest.raises(ValueError, match="zip=None"):
        env.compile_templates(tmp_path / "out.zip", incremental_key="1")
    env.compile_templates(tmp_path, zip=None, incremental_key="1")
    env = Environment(
        loader=loader, extensions=[ChangeText], keep_trailing_newline=True
    )
    env.compile_templates(tmp_path, zip=None, incremental_key="1", extensions=["html"])
    assert len(modules(tmp_path)) == 1
    assert (
        Environment(loader=ModuleLoader(tmp_path)).get_template("page.html").render()
        == "changed\n"
    )


def test_incremental_compile(tmp_path):
    sources = {"page": "{{ 'a'|version }}", "child": "{% extends 'page' %}"}
    output = tmp_path / "out"
    env = Environment(loader=DictLoader(sources))
    env.filters["version"] = lambda x: x + "1"

    def build(key):
        messages = []
        env.compile_templates(
            output, zip=None, incremental_key=key, log_function=messages.append
        )
        return [m for m in messages if m.startswith("Reused")]

    def check_clean(label):
        clean = tmp_path / label
        env.compile_templates(clean, zip=None, ignore_errors=False)
        assert modules(output) == modules(clean)

    assert build("v1") == []
    check_clean("first")
    assert len(build("v1")) == 2
    assert (
        Environment(loader=ModuleLoader(output)).get_template("child").render() == "a1"
    )

    module = output / ModuleLoader.get_module_filename("page")
    cached = output / "__pycache__" / (module.stem + ".test.pyc")
    py_compile.compile(
        str(module),
        cfile=str(cached),
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
    )
    sources["page"] = "{{ 'b'|version }}"
    assert len(build("v1")) == 1
    assert not cached.exists()
    assert (
        Environment(loader=ModuleLoader(output)).get_template("child").render() == "b1"
    )
    check_clean("edit")

    env.filters["version"] = lambda x: x + "2"
    assert build("v2") == []
    assert (
        Environment(loader=ModuleLoader(output)).get_template("child").render() == "b2"
    )
    check_clean("config")

    unrelated = output / "other.py"
    unrelated.write_text("ok")
    del sources["page"]
    assert len(build("v2")) == 1
    check_clean("deleted")
    assert unrelated.read_text() == "ok"

    child = output / ModuleLoader.get_module_filename("child")
    child.write_text("damaged")
    build("v2")
    check_clean("repaired")
    child.unlink()
    build("v2")
    check_clean("restored")


def test_incremental_errors_and_retry(tmp_path, monkeypatch):
    sources = {"a": "old", "b": "ok"}
    env = Environment(loader=DictLoader(sources))

    def build(ignore=False):
        env.compile_templates(
            tmp_path, zip=None, incremental_key="1", ignore_errors=ignore
        )

    build()
    before = modules(tmp_path)
    sources.update(a="new", b="{% if %}")
    with pytest.raises(TemplateSyntaxError):
        build()
    assert modules(tmp_path) == before

    def fail_publish(src, dst):
        raise OSError("simulated publish failure")

    with monkeypatch.context() as mp:
        mp.setattr(os, "replace", fail_publish)
        with pytest.raises(OSError, match="simulated publish failure"):
            build(ignore=True)
    build(ignore=True)
    assert len(modules(tmp_path)) == 1
    assert (
        Environment(loader=ModuleLoader(tmp_path)).get_template("a").render() == "new"
    )


def test_concurrent_incremental_builds(tmp_path):
    first = Environment(loader=DictLoader({"a": "old", "old": "old"}))
    second = Environment(loader=DictLoader({"a": "new", "new": "new"}))
    entered = Event()
    release = Event()

    def log(message):
        if message.startswith("Compiled") and not entered.is_set():
            entered.set()
            assert release.wait(5)

    def build(env, logger=None):
        env.compile_templates(
            tmp_path, zip=None, incremental_key="1", log_function=logger
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(build, first, log)
        assert entered.wait(5)
        two = pool.submit(build, second)
        release.set()
        one.result()
        two.result()
    clean = tmp_path / "clean"
    second.compile_templates(clean, zip=None)
    assert modules(tmp_path) == modules(clean)
