"""Extraction of symbol definitions from a Tree-sitter tree."""

from tree_sitter import Node

from repo_map.model import Symbol, SymbolKind
from repo_map.parser import line_of, node_text
from repo_map.scopes import DEFINITION_TYPES


def collect_symbols(tree_root: Node, module: str, file: str) -> list[Symbol]:
    """The module itself plus every class, function and method defined in it."""
    module_end = tree_root.end_point.row + 1
    symbols = [Symbol(module, "module", file, 1, end_line=module_end)]

    def visit(node: Node, prefix: str, in_class: bool) -> None:
        for child in node.named_children:
            definition = child
            if child.type == "decorated_definition":
                # the decorator is evaluated outside; the definition is in the `definition` field
                definition = child.child_by_field_name("definition") or child
            if definition.type not in DEFINITION_TYPES:
                visit(child, prefix, in_class)
                continue

            name_node = definition.child_by_field_name("name")
            body = definition.child_by_field_name("body")
            if name_node is None or body is None:
                continue

            is_class = definition.type == "class_definition"
            kind: SymbolKind = "class" if is_class else ("method" if in_class else "function")
            qualified_name = f"{prefix}.{node_text(name_node)}"
            is_async = any(c.type == "async" for c in definition.children)
            end_line = definition.end_point.row + 1
            symbols.append(Symbol(qualified_name, kind, file, line_of(definition), is_async, end_line=end_line))
            visit(body, qualified_name, is_class)

    visit(tree_root, module, False)
    return symbols
