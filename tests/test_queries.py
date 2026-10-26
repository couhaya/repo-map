from pathlib import Path

from repo_map.index import RepoIndex

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_pkg"
HELPER = "tiny_pkg.b.helper"


def test_references():
    index = RepoIndex.build(FIXTURE)
    got = [(r.kind, r.file, r.line, r.scope) for r in index.references(HELPER)]
    assert got == [
        ("import", "tiny_pkg/a.py", 4, "tiny_pkg.a"),
        ("call", "tiny_pkg/a.py", 8, "tiny_pkg.a.public_api"),
        ("call", "tiny_pkg/b.py", 11, "tiny_pkg.b.Formatter.format"),
    ]
    # `from . import b` references the module itself
    assert [(r.kind, r.line) for r in index.references("tiny_pkg.b")] == [("import", 3)]


def test_callers():
    index = RepoIndex.build(FIXTURE)
    names = [s.qualified_name for s in index.callers(HELPER)]
    assert names == ["tiny_pkg.a.public_api", "tiny_pkg.b.Formatter.format"]
    assert index.callers("tiny_pkg.a.public_api") == []


def test_path():
    index = RepoIndex.build(FIXTURE)
    assert index.path("tiny_pkg.a.public_api", "tiny_pkg.b.normalize") == [
        "tiny_pkg.a.public_api",
        HELPER,
        "tiny_pkg.b.normalize",
    ]
    assert index.path("tiny_pkg.b.normalize", "tiny_pkg.a.public_api") is None
    assert index.path(HELPER, HELPER) == [HELPER]


def test_references_follow_reexport(tmp_path: Path):
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "__init__.py").write_text("from .b import f as f\n")
    (root / "b.py").write_text("def f():\n    pass\n")
    (root / "c.py").write_text("from pkg import f as g\n\n\ndef run():\n    g()\n")
    index = RepoIndex.build(root)
    got = [(r.kind, r.file, r.line) for r in index.references("pkg.b.f")]
    # the re-export itself, the import through it, and the call
    assert got == [
        ("import", "pkg/__init__.py", 1),
        ("import", "pkg/c.py", 1),
        ("call", "pkg/c.py", 5),
    ]
    assert [s.qualified_name for s in index.callers("pkg.b.f")] == ["pkg.c.run"]
