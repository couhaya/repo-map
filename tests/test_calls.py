from pathlib import Path

from repo_map.index import RepoIndex

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_pkg"

FILES = {
    "__init__.py": "from .b import helper as helper\n",
    "b.py": """\
def normalize(v):
    return v


def helper(v):
    return normalize(v)


class Formatter:
    def format(self, v):
        return self._wrap(helper(v))

    def _wrap(self, v):
        return v

    def missing(self):
        return self._nope()

    def nested(self):
        def inner():
            return self._wrap(1)

        return inner()

    @classmethod
    def make(cls):
        return cls.format(None, 1)
""",
    "a.py": """\
import json
import os.path
import pkg.b
import pkg.b as bb
from . import b
from .b import Formatter
from .b import helper as run_helper
from pkg import helper as reexported


def outer():
    def inner():
        return 1

    return inner()


def shadow_param(run_helper):
    return run_helper(1)


def shadow_assign():
    run_helper = len
    return run_helper([])


def nested_import():
    from . import b as b2

    return b2.helper(1)


def calls():
    run_helper(1)
    b.helper(1)
    bb.helper(1)
    pkg.b.helper(1)
    reexported(1)
    Formatter()
    b.Formatter()
    json.dumps({})
    os.path.join("a")
    len([])
    mystery(1)
""",
    "c.py": """\
def make(n):
    return lambda f: f


@make(1)
def decorated():
    return make(2)
""",
}


def build(tmp_path: Path) -> RepoIndex:
    root = tmp_path / "pkg"
    root.mkdir()
    for name, text in FILES.items():
        (root / name).write_text(text)
    return RepoIndex.build(root)


def sites(index: RepoIndex, scope: str) -> dict[str, tuple]:
    return {s.expression: (s.resolution, s.target, s.reason) for s in index.call_sites(scope)}


def test_tiny_pkg_render():
    index = RepoIndex.build(FIXTURE)
    got = {
        s.expression: (s.resolution, s.target, s.line)
        for s in index.call_sites("tiny_pkg.a.render")
    }
    assert got == {
        "b.Formatter": ("internal", "tiny_pkg.b.Formatter", 12),
        "json.dumps": ("external", "json.dumps", 13),
        "formatter.format": ("unresolved", None, 13),
    }
    (call,) = index.call_sites("tiny_pkg.a.public_api")
    assert (call.target, call.line) == ("tiny_pkg.b.helper", 8)


def test_module_level_rules(tmp_path: Path):
    index = build(tmp_path)
    got = {e: v[:2] for e, v in sites(index, "pkg.a.calls").items()}
    helper = ("internal", "pkg.b.helper")
    assert got == {
        "run_helper": helper,  # from-import with alias
        "b.helper": helper,  # from . import module
        "bb.helper": helper,  # import pkg.b as bb
        "pkg.b.helper": helper,  # plain `import pkg.b`
        "reexported": helper,  # re-export through __init__.py
        "Formatter": ("internal", "pkg.b.Formatter"),  # the class itself
        "b.Formatter": ("internal", "pkg.b.Formatter"),
        "json.dumps": ("external", "json.dumps"),
        "os.path.join": ("external", "os.path.join"),
        "len": ("external", "builtins.len"),
        "mystery": ("unresolved", None),
    }


def test_local_names(tmp_path: Path):
    index = build(tmp_path)
    assert sites(index, "pkg.a.outer") == {"inner": ("internal", "pkg.a.outer.inner", None)}
    local = ("unresolved", None, "local variable")
    assert sites(index, "pkg.a.shadow_param") == {"run_helper": local}
    assert sites(index, "pkg.a.shadow_assign") == {"run_helper": local}
    assert sites(index, "pkg.a.nested_import") == {"b2.helper": local}


def test_self_calls(tmp_path: Path):
    index = build(tmp_path)
    assert sites(index, "pkg.b.Formatter.format") == {
        "self._wrap": ("internal", "pkg.b.Formatter._wrap", None),
        "helper": ("internal", "pkg.b.helper", None),
    }
    assert sites(index, "pkg.b.Formatter.missing") == {
        "self._nope": ("unresolved", None, "not defined in class")
    }
    assert sites(index, "pkg.b.Formatter.nested") == {
        "inner": ("internal", "pkg.b.Formatter.nested.inner", None)
    }
    # `self` inside a function nested in a method, and `cls` in a classmethod: unresolved
    assert sites(index, "pkg.b.Formatter.nested.inner")["self._wrap"][0] == "unresolved"
    assert sites(index, "pkg.b.Formatter.make")["cls.format"][0] == "unresolved"


def test_decorator_scope(tmp_path: Path):
    index = build(tmp_path)
    # the decorator call belongs to the module, the call in the body to the function
    assert [s.expression for s in index.call_sites("pkg.c")] == ["make"]
    assert [s.expression for s in index.call_sites("pkg.c.decorated")] == ["make"]


STAR_FILES = {
    "__init__.py": "",
    "b.py": "def helper(v):\n    return v\n",
    "d.py": """\
from .b import *


class Base:
    def ping(self):
        pass


class Child(Base):
    def run(self, obj):
        self.ping()
        super().ping()
        getattr(self, "ping")()
        obj.ping()


def uses_star():
    return helper(1)
""",
}


def test_no_false_edges(tmp_path: Path):
    root = tmp_path / "pkg"
    root.mkdir()
    for name, text in STAR_FILES.items():
        (root / name).write_text(text)
    index = RepoIndex.build(root)
    run = sites(index, "pkg.d.Child.run")
    assert run["self.ping"] == ("unresolved", None, "not defined in class")  # base class
    assert run["super().ping"][0] == "unresolved"
    assert run["obj.ping"] == ("unresolved", None, "local variable")  # no type inference
    assert all(v[0] != "internal" for v in run.values())
    assert sites(index, "pkg.d.uses_star")["helper"][0] == "unresolved"  # import *


def test_module_level_lambda_shadows(tmp_path: Path):
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "__init__.py").write_text("")
    (root / "m.py").write_text(
        "def helper():\n"
        "    pass\n"
        "\n"
        "\n"
        "f = lambda helper: helper()\n"
        "vals = [helper() for helper in f]\n"
    )
    index = RepoIndex.build(root)
    got = [(s.expression, s.resolution) for s in index.call_sites("pkg.m")]
    assert got == [("helper", "unresolved"), ("helper", "unresolved")]
