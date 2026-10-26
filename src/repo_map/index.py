"""Repository index: symbols, imports, call sites, references.

The module naming convention is fixed by the assignment and already implemented below:
`--root` points at a package directory, and its name is the top-level package.

    --root ../fastapi/fastapi
    fastapi/__init__.py              -> fastapi
    fastapi/applications.py          -> fastapi.applications
    fastapi/openapi/utils.py         -> fastapi.openapi.utils
"""

import builtins
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from repo_map.calls import Result, collect_calls
from repo_map.graph import CallGraph
from repo_map.imports import collect_imports
from repo_map.model import CallSite, Import, Reference, Symbol
from repo_map.parser import parse_file
from repo_map.symbols import collect_symbols

Outcome = tuple[Literal["internal", "external"], str]
BUILTINS = frozenset(dir(builtins))


def iter_python_files(root: Path) -> Iterator[Path]:
    """All .py files under root, skipping hidden directories and __pycache__."""
    for path in sorted(root.rglob("*.py")):
        parts = path.relative_to(root).parts
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue
        yield path


def module_name(root: Path, path: Path) -> str:
    parts = [root.name, *path.relative_to(root).with_suffix("").parts]
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def relative_file(root: Path, path: Path) -> str:
    """The `file` field of the output: relative to the parent of root, with forward slashes."""
    return path.relative_to(root.parent).as_posix()


class RepoIndex:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._symbols: dict[str, list[Symbol]] = {}
        self._modules: set[str] = set()
        self._imports: list[Import] = []
        self._bindings: dict[tuple[str, str], set[str]] = {}
        self._calls_by_scope: dict[str, list[CallSite]] = {}
        self._references: dict[str, list[Reference]] = {}
        self._graph = CallGraph.from_call_sites([])

    @classmethod
    def build(cls, root: Path) -> "RepoIndex":
        index = cls(root)
        parsed = []
        for path in iter_python_files(root):
            tree = parse_file(path)
            module = module_name(root, path)
            file = relative_file(root, path)
            parsed.append((tree, module, file))
            index._modules.add(module)
            for symbol in collect_symbols(tree.root_node, module, file):
                index._symbols.setdefault(symbol.qualified_name, []).append(symbol)
            index._imports.extend(
                collect_imports(tree.root_node, module, file, path.name == "__init__.py")
            )
        index._build_bindings()
        # call sites need the complete symbol table and bindings, hence a second pass
        for tree, module, file in parsed:
            for site in collect_calls(tree.root_node, module, file, index):
                index._calls_by_scope.setdefault(site.scope, []).append(site)
        all_sites = [s for sites in index._calls_by_scope.values() for s in sites]
        index._graph = CallGraph.from_call_sites(all_sites)
        index._collect_references(all_sites)
        return index

    def _collect_references(self, sites: list[CallSite]) -> None:
        for imp in self._imports:
            # `import a.b` imports the module a.b; `from m import n` imports m.n
            written = imp.module if imp.name is None else imp.target
            target = self._follow(written, frozenset()) if written else None
            if target is not None:
                ref = Reference(target, "import", imp.file, imp.line, imp.scope)
                self._references.setdefault(target, []).append(ref)
        for site in sites:
            if site.resolution == "internal" and site.target is not None:
                ref = Reference(site.target, "call", site.file, site.line, site.scope)
                self._references.setdefault(site.target, []).append(ref)
        for refs in self._references.values():
            refs.sort(key=lambda r: (r.file, r.line))

    def _build_bindings(self) -> None:
        for imp in self._imports:
            # only module-level imports; imports inside functions/classes stay unresolved
            if imp.target and imp.scope in self._modules:
                self._bindings.setdefault((imp.scope, imp.alias), set()).add(imp.target)

    def _member(self, owner: str, name: str, seen: frozenset[tuple[str, str]]) -> str | None:
        """`owner.name`: a definition inside owner, or whatever an import in owner binds."""
        candidate = f"{owner}.{name}"
        if candidate in self._symbols:
            return candidate
        key = (owner, name)
        if key in seen:  # import cycle
            return None
        results = {self._follow(t, seen | {key}) for t in self._bindings.get(key, ())}
        # several imports of one name (try/except ImportError) must agree, otherwise unknown
        return results.pop() if len(results) == 1 else None

    def _follow(self, dotted: str, seen: frozenset[tuple[str, str]]) -> str | None:
        """Resolve an absolute dotted name to a symbol of the project."""
        parts = dotted.split(".")
        split = next(
            (i for i in range(len(parts), 0, -1) if ".".join(parts[:i]) in self._modules),
            None,
        )
        if split is None:
            return None
        current = ".".join(parts[:split])
        for part in parts[split:]:
            found = self._member(current, part, seen)
            if found is None:
                return None
            current = found
        return current

    def _outcomes(self, owner: str, name: str) -> set[Outcome | None]:
        """What `owner.name` can mean: a project symbol, an external name, or unknown (None)."""
        outcomes: set[Outcome | None] = set()
        candidate = f"{owner}.{name}"
        if candidate in self._symbols:
            outcomes.add(("internal", candidate))
        for target in self._bindings.get((owner, name), ()):
            internal = self._follow(target, frozenset())
            if internal is not None:
                outcomes.add(("internal", internal))
            elif target.split(".")[0] != self.root.name:
                outcomes.add(("external", target))
            else:  # points into the project, but we cannot follow it
                outcomes.add(None)
        return outcomes

    def _descend(self, start: Outcome, rest: list[str]) -> Result:
        """Follow attributes `rest` from a resolved start."""
        kind, target = start
        for i, part in enumerate(rest):
            if kind == "external":  # outside the project: just extend the dotted name
                return "external", ".".join([target, *rest[i:]]), None
            outcomes = self._outcomes(target, part)
            if None in outcomes:
                return "unresolved", None, "unknown name"
            if len(outcomes) > 1:
                return "unresolved", None, "ambiguous name"
            if not outcomes:
                owner_kind = self._symbols[target][0].kind
                reason = "not defined in class" if owner_kind == "class" else "unknown attribute"
                return "unresolved", None, reason
            kind, target = next(iter(outcomes))  # type: ignore[misc]
        if kind == "internal" and self._symbols[target][0].kind == "module":
            return "unresolved", None, "module is not callable"
        return kind, target, None

    def resolve_name(self, module: str, parts: list[str]) -> Result:
        """Resolve a name chain written in module-level code of `module`."""
        outcomes = self._outcomes(module, parts[0])
        if not outcomes:
            if parts[0] in BUILTINS:
                return "external", ".".join(["builtins", *parts]), None
            return "unresolved", None, "unknown name"
        if None in outcomes:
            return "unresolved", None, "unknown name"
        if len(outcomes) > 1:
            return "unresolved", None, "ambiguous name"
        return self._descend(next(iter(outcomes)), parts[1:])  # type: ignore[arg-type]

    def resolve_from(self, qualified_name: str, rest: list[str]) -> Result:
        """Resolve attributes `rest` starting from a known project symbol."""
        return self._descend(("internal", qualified_name), rest)

    def resolve(self, name: str) -> str | None:
        return self._follow(name, frozenset())

    def definitions(self, qualified_name: str) -> list[Symbol]:
        return list(self._symbols.get(qualified_name, []))

    def references(self, qualified_name: str) -> list[Reference]:
        return list(self._references.get(qualified_name, []))

    def callers(self, qualified_name: str) -> list[Symbol]:
        result: list[Symbol] = []
        for name in self._graph.callers(qualified_name):
            result.extend(self._symbols.get(name, []))
        return result

    def path(self, source: str, target: str) -> list[str] | None:
        return self._graph.shortest_path(source, target)

    def call_sites(self, qualified_name: str) -> list[CallSite]:
        """All calls whose scope is this symbol: internal, external, and unresolved."""
        return list(self._calls_by_scope.get(qualified_name, []))
