"""Approximate call graph.

An edge caller -> callee exists for every call site resolved to a project symbol.
"""

import networkx as nx

from repo_map.model import CallSite


class CallGraph:
    def __init__(self, graph: "nx.DiGraph[str]") -> None:
        self._graph = graph

    @classmethod
    def from_call_sites(cls, call_sites: list[CallSite]) -> "CallGraph":
        graph: nx.DiGraph[str] = nx.DiGraph()
        for site in call_sites:
            if site.resolution == "internal" and site.target is not None:
                graph.add_edge(site.scope, site.target)
        return cls(graph)

    def callers(self, qualified_name: str) -> list[str]:
        if qualified_name not in self._graph:
            return []
        return sorted(self._graph.predecessors(qualified_name))

    def callees(self, qualified_name: str) -> list[str]:
        if qualified_name not in self._graph:
            return []
        return sorted(self._graph.successors(qualified_name))

    def shortest_path(self, source: str, target: str) -> list[str] | None:
        if source == target:
            return [source]
        if source not in self._graph or target not in self._graph:
            return None
        try:
            return nx.shortest_path(self._graph, source, target)
        except nx.NetworkXNoPath:
            return None
