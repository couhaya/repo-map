from pathlib import Path

from repo_map.imports import collect_imports
from repo_map.index import RepoIndex
from repo_map.parser import parse_bytes, parse_file

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_pkg"

FORMS = """\
import os.path
import os.path as osp
from pkg import a
from pkg import a as a2
from .a import f
from ..a import g
from ... import x
def inner():
    import json
"""


def test_tiny_pkg_imports():
    tree = parse_file(FIXTURE / "a.py")
    imports = collect_imports(tree.root_node, "tiny_pkg.a", "tiny_pkg/a.py", False)
    assert [(i.alias, i.target, i.line) for i in imports] == [
        ("json", "json", 1),
        ("b", "tiny_pkg.b", 3),
        ("run_helper", "tiny_pkg.b.helper", 4),
    ]


def test_all_import_forms():
    tree = parse_bytes(FORMS.encode())
    imports = collect_imports(tree.root_node, "pkg.sub.m", "pkg/sub/m.py", False)
    assert [(i.alias, i.target, i.scope) for i in imports] == [
        ("os", "os", "pkg.sub.m"),  # plain dotted import binds the top-level name
        ("osp", "os.path", "pkg.sub.m"),
        ("a", "pkg.a", "pkg.sub.m"),
        ("a2", "pkg.a", "pkg.sub.m"),
        ("f", "pkg.sub.a.f", "pkg.sub.m"),  # `.a` is a sibling
        ("g", "pkg.a.g", "pkg.sub.m"),  # `..a` is one level up
        ("x", "", "pkg.sub.m"),  # climbs above the top-level package: unknown
        ("json", "json", "pkg.sub.m.inner"),
    ]


def make_pkg(tmp_path: Path) -> Path:
    root = tmp_path / "pkg"
    (root / "sub").mkdir(parents=True)
    files = {
        "__init__.py": "from .sub import g\n",
        "a.py": "def f():\n    pass\n",
        "sub/__init__.py": "from ..a import f as g\n",
        "c.py": "import pkg.a as alias\nfrom . import a as a3\nfrom .a import f as ff\n",
        "d.py": "import pkg.a\n",
        "p.py": "from .q import z\n",
        "q.py": "from .p import z\n",
    }
    for name, text in files.items():
        (root / name).write_text(text)
    return root


def test_resolve_through_imports(tmp_path: Path):
    index = RepoIndex.build(make_pkg(tmp_path))
    assert index.resolve("pkg.g") == "pkg.a.f"  # re-export chain through two __init__
    assert index.resolve("pkg.sub.g") == "pkg.a.f"
    assert index.resolve("pkg.c.ff") == "pkg.a.f"  # from-import with alias
    assert index.resolve("pkg.c.alias.f") == "pkg.a.f"  # import module as alias + attribute
    assert index.resolve("pkg.c.a3.f") == "pkg.a.f"  # from . import module as alias
    assert index.resolve("pkg.d.pkg.a.f") == "pkg.a.f"  # plain `import pkg.a` binds `pkg`
    assert index.resolve("pkg.nope") is None
    assert index.resolve("pkg.p.z") is None  # import cycle must not hang
