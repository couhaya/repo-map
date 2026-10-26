"""Call sites and their resolution."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from tree_sitter import Node

from repo_map.model import CallSite, Resolution
from repo_map.parser import line_of, node_text
from repo_map.scopes import DEFINITION_TYPES

Result = tuple[Resolution, str | None, str | None]  # resolution, target, reason


class Resolver(Protocol):
    def resolve_name(self, module: str, parts: list[str]) -> Result: ...

    def resolve_from(self, qualified_name: str, rest: list[str]) -> Result: ...


@dataclass(frozen=True)
class Frame:
    """One enclosing scope of a call: the module, a class or a function."""

    qname: str
    kind: str  # "module" | "class" | "function"
    params: frozenset[str] = frozenset()
    assigned: frozenset[str] = frozenset()  # assignments, loop vars, `as` targets, imports...
    defs: frozenset[str] = frozenset()  # nested def/class names
    self_name: str | None = None  # instance parameter of a plain method
    class_name: str | None = None  # qualified name of the owning class


def _targets(node: Node) -> Iterator[str]:
    """Names bound by an assignment-like target; attributes and subscripts bind nothing."""
    if node.type == "identifier":
        yield node_text(node)
    elif node.type not in ("attribute", "subscript"):
        for child in node.named_children:
            yield from _targets(child)


def param_names(params: Node | None) -> list[str]:
    names: list[str] = []
    if params is None:
        return names
    for param in params.named_children:
        if param.type in ("default_parameter", "typed_default_parameter"):
            target = param.child_by_field_name("name")
        elif param.type == "typed_parameter":
            # the first child is the name; the rest is the annotation
            target = param.named_children[0] if param.named_children else None
        else:
            target = param
        if target is not None:
            names.extend(_targets(target))
    return names


def collect_bound(body: Node, inline_only: bool = False) -> tuple[set[str], set[str]]:
    """Names bound directly in a scope: (assigned, defined by a nested def/class).

    Over-approximating `assigned` is safe: a wrongly "local" name only makes a call
    unresolved, it never creates a false edge. With inline_only=True only lambda
    parameters and comprehension variables are collected: that is all module-level
    code needs, its ordinary assignments and imports are the module's own names.
    """
    assigned: set[str] = set()
    defs: set[str] = set()
    stack = [body]
    while stack:
        node = stack.pop()
        if node.type in DEFINITION_TYPES:
            name = node.child_by_field_name("name")
            inner = node.child_by_field_name("body")
            if name is not None:
                defs.add(node_text(name))
            # decorators, defaults and base classes belong to this scope, the body does not
            stack.extend(c for c in node.named_children if c != inner)
            continue
        if node.type == "lambda":
            assigned.update(param_names(node.child_by_field_name("parameters")))
        elif node.type == "for_in_clause":
            left = node.child_by_field_name("left")
            if left is not None:
                assigned.update(_targets(left))
        elif not inline_only:
            if node.type in ("assignment", "augmented_assignment", "for_statement"):
                left = node.child_by_field_name("left")
                if left is not None:
                    assigned.update(_targets(left))
            elif node.type == "named_expression":
                name = node.child_by_field_name("name")
                if name is not None:
                    assigned.update(_targets(name))
            elif node.type in ("import_statement", "import_from_statement"):
                for item in node.children_by_field_name("name"):
                    if item.type == "dotted_name":
                        assigned.add(node_text(item).split(".")[0])
            # `x as y` in with / except / import aliases / match
            children = node.children
            for i, child in enumerate(children[:-1]):
                if child.type == "as":
                    assigned.update(_targets(children[i + 1]))
        stack.extend(node.named_children)
    return assigned, defs


def _is_plain_method(defn: Node) -> bool:
    parent = defn.parent
    if parent is None or parent.type != "decorated_definition":
        return True
    for decorator in parent.named_children:
        if decorator.type != "decorator":
            continue
        if node_text(decorator).lstrip("@").strip() in ("staticmethod", "classmethod"):
            return False
    return True


def _enter(defn: Node, body: Node, qname: str, outer: Frame) -> Frame:
    assigned, defs = collect_bound(body)
    if defn.type == "class_definition":
        return Frame(qname, "class", assigned=frozenset(assigned), defs=frozenset(defs))
    params_node = defn.child_by_field_name("parameters")
    self_name = None
    if outer.kind == "class" and params_node is not None and _is_plain_method(defn):
        first = params_node.named_children[0] if params_node.named_children else None
        if first is not None and first.type == "identifier":
            name = node_text(first)
            if name not in assigned and name not in defs:
                self_name = name
    return Frame(
        qname,
        "function",
        params=frozenset(param_names(params_node)),
        assigned=frozenset(assigned),
        defs=frozenset(defs),
        self_name=self_name,
        class_name=outer.qname if self_name else None,
    )


def dotted_parts(node: Node) -> list[str] | None:
    """`a.b.c` -> ["a", "b", "c"]; None if the receiver is not a plain name chain."""
    parts: list[str] = []
    while node.type == "attribute":
        attribute = node.child_by_field_name("attribute")
        obj = node.child_by_field_name("object")
        if attribute is None or obj is None:
            return None
        parts.append(node_text(attribute))
        node = obj
    if node.type != "identifier":
        return None
    parts.append(node_text(node))
    parts.reverse()
    return parts


def _resolve(parts: list[str], frames: list[Frame], resolver: Resolver) -> Result:
    first, rest = parts[0], parts[1:]
    innermost = frames[-1]
    if innermost.self_name == first and innermost.class_name is not None:
        if len(parts) == 2:
            return resolver.resolve_from(innermost.class_name, rest)
        return "unresolved", None, "dynamic receiver"  # self.attr.method()
    for i in range(len(frames) - 1, -1, -1):
        frame = frames[i]
        if frame.kind == "class" and i != len(frames) - 1:
            continue  # a class body is not visible from functions nested in it
        if first in frame.params or first in frame.assigned:
            return "unresolved", None, "local variable"
        if frame.kind != "module" and first in frame.defs:
            return resolver.resolve_from(f"{frame.qname}.{first}", rest)
    return resolver.resolve_name(frames[0].qname, parts)


def collect_calls(tree_root: Node, module: str, file: str, resolver: Resolver) -> list[CallSite]:
    sites: list[CallSite] = []

    def record(node: Node, frames: list[Frame]) -> None:
        function = node.child_by_field_name("function")
        if function is None:
            return
        parts = dotted_parts(function)
        if parts is None:
            resolution, target, reason = "unresolved", None, "dynamic receiver"
        else:
            resolution, target, reason = _resolve(parts, frames, resolver)
        expression = " ".join(node_text(function).split())
        site = CallSite(
            expression, file, line_of(node), frames[-1].qname, resolution, target, reason
        )
        sites.append(site)

    def visit(node: Node, frames: list[Frame]) -> None:
        if node.type == "call":
            record(node, frames)
        body = None
        inner_frames = frames
        if node.type in DEFINITION_TYPES:
            name = node.child_by_field_name("name")
            body = node.child_by_field_name("body")
            if name is not None and body is not None:
                qname = f"{frames[-1].qname}.{node_text(name)}"
                inner_frames = [*frames, _enter(node, body, qname, frames[-1])]
        for child in node.named_children:
            # only the body gets the new scope; decorators, defaults and bases stay outside
            visit(child, inner_frames if body is not None and child == body else frames)

    module_frame = Frame(
        module, "module", assigned=frozenset(collect_bound(tree_root, inline_only=True)[0])
    )
    visit(tree_root, [module_frame])
    return sites
