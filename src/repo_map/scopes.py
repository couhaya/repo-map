"""Walking a tree while tracking the nearest enclosing symbol."""

from collections.abc import Iterator

from tree_sitter import Node

from repo_map.parser import node_text

DEFINITION_TYPES = {"function_definition", "class_definition"}


def walk_scopes(node: Node, scope: str) -> Iterator[tuple[Node, str]]:
    """Yield (node, qualified name of the enclosing module/class/function) for every node."""
    yield node, scope
    inner = scope
    body = None
    if node.type in DEFINITION_TYPES:
        name_node = node.child_by_field_name("name")
        body = node.child_by_field_name("body")
        if name_node is not None and body is not None:
            inner = f"{scope}.{node_text(name_node)}"
    for child in node.named_children:
        yield from walk_scopes(child, inner if body is not None and child == body else scope)
