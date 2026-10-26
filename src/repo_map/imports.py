"""Extraction of import statements."""

from tree_sitter import Node

from repo_map.model import Import
from repo_map.parser import line_of, node_text
from repo_map.scopes import walk_scopes


def _name_and_alias(item: Node) -> tuple[str, str | None]:
    """`a.b` -> ("a.b", None); `a.b as c` -> ("a.b", "c")."""
    if item.type == "aliased_import":
        name = item.child_by_field_name("name")
        alias = item.child_by_field_name("alias")
        assert name is not None and alias is not None
        return node_text(name), node_text(alias)
    return node_text(item), None


def _absolute_module(written: str, package: str) -> str | None:
    """Turn the module of a `from` import into an absolute name; None if it climbs too high."""
    level = len(written) - len(written.lstrip("."))
    rest = written[level:]
    if level == 0:
        return rest
    parts = package.split(".")
    keep = len(parts) - (level - 1)
    if keep < 1:
        return None
    base = ".".join(parts[:keep])
    return f"{base}.{rest}" if rest else base


def collect_imports(tree_root: Node, module: str, file: str, is_package: bool) -> list[Import]:
    # relative imports are relative to the package: the module itself for __init__.py
    package = module if is_package else module.rpartition(".")[0]
    result: list[Import] = []
    for node, scope in walk_scopes(tree_root, module):
        line = line_of(node)
        if node.type == "import_statement":
            for item in node.children_by_field_name("name"):
                dotted, alias = _name_and_alias(item)
                if alias is None:
                    # `import a.b.c` binds only the top-level name `a`
                    top = dotted.split(".")[0]
                    result.append(Import(dotted, None, top, file, line, scope, top))
                else:
                    result.append(Import(dotted, None, alias, file, line, scope, dotted))
        elif node.type == "import_from_statement":
            module_node = node.child_by_field_name("module_name")
            if module_node is None:
                continue
            written = node_text(module_node)
            absolute = _absolute_module(written, package)
            for item in node.children_by_field_name("name"):  # `import *` has no name field
                name, alias = _name_and_alias(item)
                target = f"{absolute}.{name}" if absolute else ""
                result.append(Import(written, name, alias or name, file, line, scope, target))
    return result
