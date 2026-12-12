"""Persistent cache for incremental builds of template module directories."""

import json
import os
import sqlite3
import sys
import typing as t
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .exceptions import TemplateSyntaxError
from .loaders import ModuleLoader

if t.TYPE_CHECKING:
    from .environment import Environment


def _publish(db: sqlite3.Connection, target: Path) -> None:
    # Publish the latest committed build. A failed write leaves the complete
    # desired state (including pending removals) available for the next run.
    with db, TemporaryDirectory(dir=target) as staging:
        db.execute("BEGIN IMMEDIATE")
        existing = set(os.listdir(target))
        bytecode: t.Dict[str, t.List[Path]] = {}
        for pyc in (target / "__pycache__").glob("tmpl_*.pyc"):
            bytecode.setdefault(pyc.name.partition(".")[0], []).append(pyc)
        for name, code in db.execute("SELECT name, code FROM modules"):
            path = target / ModuleLoader.get_module_filename(name)
            if code is not None and path.name in existing:
                try:
                    if path.read_bytes() == code:
                        continue
                except FileNotFoundError:
                    pass

            # Timestamp-based pycs can survive a same-size edit in one second.
            for pyc in bytecode.get(path.stem, ()):
                try:
                    pyc.unlink()
                except FileNotFoundError:
                    pass
            if code is None:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            else:
                temp = Path(staging) / path.name
                temp.write_bytes(code)
                os.replace(temp, path)
        db.execute("DELETE FROM modules WHERE code IS NULL")


def compile_directory(
    env: "Environment",
    target: t.Union[str, "os.PathLike[str]"],
    extensions: t.Optional[t.Collection[str]],
    filter_func: t.Optional[t.Callable[[str], bool]],
    log: t.Callable[[str], None],
    ignore_errors: bool,
    key: str,
) -> None:
    assert env.loader is not None
    directory = Path(target)
    directory.mkdir(parents=True, exist_ok=True)
    log(f"Compiling into folder {target!r}")
    # The caller's key covers opaque inputs such as stateful Python callbacks.
    settings = (
        key,
        __version__,
        sys.version_info[:2],
        type(env).__module__,
        type(env).__qualname__,
        env.code_generator_class.__module__,
        env.code_generator_class.__qualname__,
        env.is_async,
        env.sandboxed,
        env.optimized,
        env.autoescape if isinstance(env.autoescape, bool) else None,
        env.block_start_string,
        env.block_end_string,
        env.variable_start_string,
        env.variable_end_string,
        env.comment_start_string,
        env.comment_end_string,
        env.line_statement_prefix,
        env.line_comment_prefix,
        env.trim_blocks,
        env.lstrip_blocks,
        env.newline_sequence,
        env.keep_trailing_newline,
        [ext.identifier for ext in env.iter_extensions()],
    )
    config = sha256(json.dumps(settings).encode("ascii"))
    with closing(sqlite3.connect(directory / ".jinja-build.sqlite3")) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules "
                "(name TEXT PRIMARY KEY, fingerprint BLOB, code BLOB)"
            )
            previous = dict(db.execute("SELECT name, fingerprint FROM modules"))
            for name in env.list_templates(extensions, filter_func):
                source, filename, _ = env.loader.get_source(env, name)
                signature = config.copy()
                signature.update(json.dumps(filename).encode("ascii") + b"\0")
                signature.update(source.encode("utf-8", "surrogatepass"))
                digest = signature.digest()
                module = ModuleLoader.get_module_filename(name)
                if previous.get(name) == digest:
                    log(f'Reused "{name}" as {module}')
                else:
                    try:
                        code = env.compile(source, name, filename, True, True)
                    except TemplateSyntaxError as e:
                        if not ignore_errors:
                            raise
                        log(f'Could not compile "{name}": {e}')
                        continue
                    db.execute(
                        "INSERT OR REPLACE INTO modules VALUES (?, ?, ?)",
                        (name, digest, code.encode("utf-8")),
                    )
                    log(f'Compiled "{name}" as {module}')
                previous.pop(name, None)
            db.executemany(
                "UPDATE modules SET fingerprint=NULL, code=NULL WHERE name=?",
                ((name,) for name in previous),
            )
        _publish(db, directory)
    log("Finished compiling templates")
