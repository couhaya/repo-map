"""Impact analysis between two Git revisions."""

import json
import subprocess
from pathlib import Path
from typing import Any

from repo_map.index import RepoIndex
from repo_map.model import Symbol
from repo_map.parser import parse_bytes


class ImpactError(Exception):
    code: int = 1


class RevisionError(ImpactError):
    code = 1


class RootError(ImpactError):
    code = 2


class PackageError(ImpactError):
    code = 2


def run_git(git_root: Path, *args: str) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(git_root), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return res.stdout.strip()
    except subprocess.CalledProcessError as e:
        raise ImpactError(e.stderr.strip() or e.stdout.strip() or str(e)) from e


def get_git_info(root_arg: Path) -> tuple[Path, str]:
    search_dir = root_arg
    while search_dir != search_dir.parent and not search_dir.exists():
        search_dir = search_dir.parent
    if not search_dir.exists():
        search_dir = Path.cwd()
    try:
        toplevel = run_git(search_dir, "rev-parse", "--show-toplevel")
        git_root = Path(toplevel)
    except ImpactError as e:
        raise RootError(f"--root is not inside a git repository: {root_arg}") from e

    resolved_root = root_arg.resolve() if root_arg.exists() else root_arg
    try:
        rel_path = resolved_root.relative_to(git_root).as_posix()
    except ValueError:
        rel_path = root_arg.as_posix()
    return git_root, rel_path


def build_index_from_git(git_root: Path, rev: str, package_rel_path: str) -> RepoIndex:
    try:
        run_git(git_root, "rev-parse", "--verify", f"{rev}^{{commit}}")
    except ImpactError as e:
        raise RevisionError(f"unknown revision: {rev}") from e

    try:
        files_str = run_git(git_root, "ls-tree", "-r", "--name-only", rev, "--", package_rel_path)
    except ImpactError:
        files_str = ""

    file_paths = [f for f in files_str.splitlines() if f.endswith(".py")]

    pkg_name = Path(package_rel_path).name
    dummy_root = git_root / package_rel_path
    index = RepoIndex(dummy_root)
    index._modules = set()

    parsed = []
    for f in file_paths:
        parts = Path(f).relative_to(package_rel_path).parts
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue
        try:
            content_bytes = subprocess.check_output(
                ["git", "-C", str(git_root), "show", f"{rev}:{f}"],
                stderr=subprocess.DEVNULL,
            )
        except subprocess.CalledProcessError:
            continue

        tree = parse_bytes(content_bytes)
        rel_parts = Path(f).relative_to(package_rel_path).with_suffix("").parts
        mod_parts = [pkg_name, *rel_parts]
        if mod_parts[-1] == "__init__":
            mod_parts.pop()
        module = ".".join(mod_parts)

        index._modules.add(module)
        from repo_map.imports import collect_imports
        from repo_map.symbols import collect_symbols

        symbols = collect_symbols(tree.root_node, module, f)
        for symbol in symbols:
            index._symbols.setdefault(symbol.qualified_name, []).append(symbol)

        is_init = Path(f).name == "__init__.py"
        index._imports.extend(collect_imports(tree.root_node, module, f, is_init))
        parsed.append((tree, module, f))

    index._build_bindings()
    for tree, module, f in parsed:
        from repo_map.calls import collect_calls

        for site in collect_calls(tree.root_node, module, f, index):
            index._calls_by_scope.setdefault(site.scope, []).append(site)

    all_sites = [s for sites in index._calls_by_scope.values() for s in sites]
    from repo_map.graph import CallGraph

    index._graph = CallGraph.from_call_sites(all_sites)
    index._collect_references(all_sites)
    return index


def parse_git_diff(
    git_root: Path, base: str, head: str, package_rel_path: str
) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    try:
        diff_output = run_git(git_root, "diff", "-U0", base, head, "--", package_rel_path)
    except ImpactError:
        diff_output = ""

    added_lines: dict[str, set[int]] = {}
    changed_lines: dict[str, set[int]] = {}
    current_file = None
    current_line = 0

    for line in diff_output.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("@@ "):
            # Example: @@ -1,1 +1,2 @@ or @@ -20,1 +20,0 @@
            parts = line.split(" ")
            for p in parts:
                if p.startswith("+"):
                    rng = p[1:].split(",")
                    if rng[0].isdigit():
                        current_line = int(rng[0])
                        count = int(rng[1]) if len(rng) > 1 and rng[1].isdigit() else 1
                        if current_file:
                            for ln in range(current_line, current_line + max(1, count)):
                                changed_lines.setdefault(current_file, set()).add(ln)
        elif line.startswith("+") and not line.startswith("+++"):
            if current_file:
                added_lines.setdefault(current_file, set()).add(current_line)
                changed_lines.setdefault(current_file, set()).add(current_line)
            current_line += 1
        elif line.startswith(" ") or line.startswith("-"):
            if line.startswith(" ") and not line.startswith("---"):
                current_line += 1

    return added_lines, changed_lines


def get_file_lines(git_root: Path, commit: str, file_path: str) -> list[str]:
    try:
        content = subprocess.check_output(
            ["git", "-C", str(git_root), "show", f"{commit}:{file_path}"],
            stderr=subprocess.DEVNULL,
        ).decode("utf-8")
        return content.splitlines()
    except Exception:
        return []


def run_impact(
    root_arg: Path, base: str, head: str, html_path: Path | None = None
) -> dict[str, Any]:
    git_root, rel_path = get_git_info(root_arg)

    for rev in (base, head):
        try:
            run_git(git_root, "rev-parse", "--verify", f"{rev}^{{commit}}")
        except ImpactError as e:
            raise RevisionError(f"unknown revision: {rev}") from e

    base_commit = run_git(git_root, "rev-parse", base)
    head_commit = run_git(git_root, "rev-parse", head)

    found = False
    if rel_path and rel_path != ".":
        for rev in (base_commit, head_commit):
            try:
                out = run_git(git_root, "ls-tree", "-d", rev, "--", rel_path)
                if out:
                    found = True
                    break
            except ImpactError:
                pass
    else:
        found = True

    if not found:
        raise PackageError(f"package directory not found in revisions: {rel_path}")

    if base_commit == head_commit:
        result = {
            "schema_version": 1,
            "base": base_commit,
            "head": head_commit,
            "nodes": [],
            "edges": [],
        }
        if html_path:
            generate_html_report(result, html_path)
        return result

    base_index = build_index_from_git(git_root, base_commit, rel_path)
    head_index = build_index_from_git(git_root, head_commit, rel_path)

    added_lines_map, changed_lines_map = parse_git_diff(git_root, base_commit, head_commit, rel_path)

    head_symbols_all = [s for syms in head_index._symbols.values() for s in syms]
    base_symbols_all = [s for syms in base_index._symbols.values() for s in syms]

    base_sym_keys = {(bs.qualified_name, bs.file) for bs in base_symbols_all}
    head_sym_keys = {(hs.qualified_name, hs.file) for hs in head_symbols_all}

    collected_nodes: dict[tuple[str, str], dict[str, Any]] = {}

    def add_node(sym: Symbol, change: str, revision: str, depth: int) -> None:
        key = (sym.qualified_name, revision)
        if key in collected_nodes:
            existing = collected_nodes[key]
            if depth < existing["depth"]:
                existing["depth"] = depth
                existing["change"] = change
                existing["symbol"] = sym
            elif depth == existing["depth"] and change != "context" and existing["change"] == "context":
                existing["change"] = change
                existing["symbol"] = sym
            return

        collected_nodes[key] = {
            "symbol": sym,
            "change": change,
            "revision": revision,
            "depth": depth,
        }

    head_lines_cache = {}
    base_lines_cache = {}

    def get_cached_lines(commit: str, file_path: str) -> list[str]:
        cache = head_lines_cache if commit == head_commit else base_lines_cache
        if file_path not in cache:
            cache[file_path] = get_file_lines(git_root, commit, file_path)
        return cache[file_path]

    # 1. Process HEAD changes (added, modified)
    head_depth0 = []
    for sym in head_symbols_all:
        if (sym.qualified_name, sym.file) not in base_sym_keys:
            head_depth0.append((sym, "added", "head"))
        else:
            file_changed = changed_lines_map.get(sym.file, set())
            if any(sym.line <= ln <= sym.end_line for ln in file_changed):
                head_depth0.append((sym, "modified", "head"))

    queue = []
    for sym, change, rev in head_depth0:
        add_node(sym, change, rev, 0)
        queue.append((sym, rev, 0, head_index))

    while queue:
        sym, rev, depth, index = queue.pop(0)
        if depth >= 2:
            continue

        caller_names = sorted(index._graph.callers(sym.qualified_name))
        for caller_name in caller_names:
            caller_syms = sorted(index._symbols.get(caller_name, []), key=lambda s: (s.file, s.line))
            for csym in caller_syms:
                next_depth = depth + 1
                add_node(csym, "context", rev, next_depth)
                queue.append((csym, rev, next_depth, index))

    # 2. Process BASE changes (removed)
    base_depth0 = []
    for sym in base_symbols_all:
        if (sym.qualified_name, sym.file) not in head_sym_keys:
            base_depth0.append((sym, "removed", "base"))

    for sym, change, rev in base_depth0:
        add_node(sym, change, rev, 0)
        queue.append((sym, rev, 0, base_index))

    while queue:
        sym, rev, depth, index = queue.pop(0)
        if depth >= 2:
            continue

        caller_names = sorted(index._graph.callers(sym.qualified_name))
        for caller_name in caller_names:
            caller_syms = sorted(index._symbols.get(caller_name, []), key=lambda s: (s.file, s.line))
            for csym in caller_syms:
                next_depth = depth + 1
                add_node(csym, "context", rev, next_depth)
                queue.append((csym, rev, next_depth, index))

    # Sort deterministically
    sorted_items = sorted(
        collected_nodes.items(),
        key=lambda item: (
            item[1]["depth"],
            item[1]["symbol"].file,
            item[1]["symbol"].line,
            item[0][0],
            item[0][1],
        ),
    )

    nodes_result = []
    node_id_map = {}
    for i, (key, info) in enumerate(sorted_items, start=1):
        nid = f"n{i}"
        node_id_map[key] = nid
        info["id"] = nid

    def get_snippet(sym: Symbol, change: str, revision: str) -> dict[str, Any]:
        commit = head_commit if revision == "head" else base_commit
        lines = get_cached_lines(commit, sym.file)

        if change in {"added", "modified"} and revision == "head":
            file_added = added_lines_map.get(sym.file, set())
            matching_added = [ln for ln in sorted(file_added) if sym.line <= ln <= sym.end_line]
            if matching_added:
                s_line = matching_added[0]
                text = lines[s_line - 1] if 0 <= s_line - 1 < len(lines) else ""
                return {"line": s_line, "text": text}

        s_line = sym.line
        text = lines[s_line - 1] if 0 <= s_line - 1 < len(lines) else ""
        return {"line": s_line, "text": text}

    for _key, info in sorted_items:
        sym = info["symbol"]
        nodes_result.append(
            {
                "id": info["id"],
                "qualified_name": sym.qualified_name,
                "kind": sym.kind,
                "change": info["change"],
                "revision": info["revision"],
                "file": sym.file,
                "line": sym.line,
                "depth": info["depth"],
                "snippet": get_snippet(sym, info["change"], info["revision"]),
            }
        )

    edges_list = []
    seen_edges = set()
    for key in sorted(collected_nodes.keys()):
        qname, rev = key
        index = head_index if rev == "head" else base_index
        for caller in sorted(index._graph.callers(qname)):
            if (caller, rev) in node_id_map:
                from_id, to_id = node_id_map[(caller, rev)], node_id_map[key]
                if (from_id, to_id) not in seen_edges:
                    seen_edges.add((from_id, to_id))
                    edges_list.append({"from": from_id, "to": to_id})
        for callee in sorted(index._graph.callees(qname)):
            if (callee, rev) in node_id_map:
                from_id, to_id = node_id_map[key], node_id_map[(callee, rev)]
                if (from_id, to_id) not in seen_edges:
                    seen_edges.add((from_id, to_id))
                    edges_list.append({"from": from_id, "to": to_id})

    edges_list.sort(key=lambda e: (e["from"], e["to"]))

    result = {
        "schema_version": 1,
        "base": base_commit,
        "head": head_commit,
        "nodes": nodes_result,
        "edges": edges_list,
    }
    if html_path:
        generate_html_report(result, html_path)
    return result


def generate_html_report(data: dict[str, Any], html_path: Path) -> None:
    nodes_json = json.dumps(data["nodes"])
    svg_html = render_svg_graph(data)
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Repo Map Impact Report</title>
    <style>
        body {{ font-family: -apple-system, sans-serif; margin: 0; padding: 20px; background: #f5f7fa; color: #333; }}
        .header {{
            background: #fff; padding: 15px 20px; border-radius: 8px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 20px;
            display: flex; justify-content: space-between; align-items: center;
        }}
        .meta {{ font-size: 13px; color: #666; }}
        .container {{ display: flex; gap: 20px; }}
        .panel {{
            background: #fff; border-radius: 8px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1); padding: 20px;
        }}
        .graph-panel {{ flex: 2; min-height: 500px; }}
        .details-panel {{ flex: 1; }}
        .controls {{ margin-bottom: 15px; display: flex; gap: 10px; align-items: center; }}
        button {{ padding: 6px 12px; border: 1px solid #ccc; background: #fff; border-radius: 4px; cursor: pointer; }}
        button.active {{ background: #0366d6; color: #fff; border-color: #0366d6; }}
        svg {{ width: 100%; height: 450px; border: 1px solid #e1e4e8; border-radius: 6px; }}
        .node {{ cursor: pointer; }}
        .node rect {{ fill: #f1f8ff; stroke: #c8e1ff; stroke-width: 2px; rx: 4px; }}
        .node.modified rect {{ fill: #fff5f5; stroke: #feb2b2; }}
        .node.added rect {{ fill: #f0fff4; stroke: #c6f6d5; }}
        .node.context rect {{ fill: #f7fafc; stroke: #e2e8f0; }}
        .node.removed rect {{ fill: #fffaf0; stroke: #feebc8; }}
        .node text {{ font-size: 12px; fill: #24292e; font-family: monospace; }}
        .edge-path {{ stroke: #d1d5db; stroke-width: 1.5px; fill: none; marker-end: url(#arrow); }}
        .badge {{
            display: inline-block; padding: 2px 6px; font-size: 11px;
            font-weight: bold; border-radius: 3px; text-transform: uppercase;
        }}
        .badge.modified {{ background: #fed7d7; color: #9b2c2c; }}
        .badge.added {{ background: #c6f6d5; color: #22543d; }}
        .badge.context {{ background: #e2e8f0; color: #4a5568; }}
        .badge.removed {{ background: #feebc8; color: #744210; }}
        pre {{
            background: #f6f8fa; padding: 10px; border-radius: 4px;
            overflow-x: auto; font-family: monospace; font-size: 12px;
        }}
        .empty-state {{ text-align: center; color: #666; padding: 50px; font-style: italic; }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>Repo Map Impact Report</h1>
            <div class="meta">Base: <code>{data["base"][:8]}</code> &rarr; Head: <code>{data["head"][:8]}</code></div>
        </div>
        <div class="meta">Nodes: {len(data["nodes"])} | Edges: {len(data["edges"])}</div>
    </div>
    <div class="container">
        <div class="panel graph-panel">
            <div class="controls">
                <span>Depth:</span>
                <button id="btn-depth-1" onclick="setDepth(1)">1</button>
                <button id="btn-depth-2" class="active" onclick="setDepth(2)">2</button>
            </div>
            <div id="graph-container">{svg_html}</div>
        </div>
        <div class="panel details-panel">
            <h3>Node Details</h3>
            <div id="details"><p class="empty-state">Click a node to inspect details.</p></div>
        </div>
    </div>
    <script>
        const nodesData = {nodes_json};
        function setDepth(depth) {{
            document.getElementById('btn-depth-1').classList.toggle('active', depth === 1);
            document.getElementById('btn-depth-2').classList.toggle('active', depth === 2);
            document.querySelectorAll('.node-group').forEach(el =>
                el.style.display = parseInt(el.getAttribute('data-depth')) <= depth ? '' : 'none'
            );
            document.querySelectorAll('.edge-path').forEach(el =>
                el.style.display = (
                    parseInt(el.getAttribute('data-from-depth')) <= depth &&
                    parseInt(el.getAttribute('data-to-depth')) <= depth
                ) ? '' : 'none'
            );
        }}
        function selectNode(nodeId) {{
            const node = nodesData.find(n => n.id === nodeId);
            if (!node) return;
            const snippetLineDiff = node.snippet.line !== node.line ?
                ` &mdash; <span style="color: #d97706;">Snippet Line ${{node.snippet.line}} (differs from def line ${{node.line}})</span>` : '';
            document.getElementById('details').innerHTML = `
                <p><strong>Qualified Name:</strong><br><code>${{node.qualified_name}}</code></p>
                <p><strong>Kind:</strong> ${{node.kind}}</p>
                <p><strong>Status:</strong> <span class="badge ${{node.change}}">${{node.change}}</span></p>
                <p><strong>Revision:</strong> ${{node.revision}}</p>
                <p><strong>File:</strong> ${{node.file}} (Line ${{node.line}})</p>
                <p><strong>Snippet (Line ${{node.snippet.line}}):</strong>${{snippetLineDiff}}</p>
                <pre><code>${{escapeHtml(node.snippet.text)}}</code></pre>
            `;
        }}
        function escapeHtml(str) {{
            return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        }}
    </script>
</body>
</html>
"""
    html_path.write_text(html_content, encoding="utf-8")


def render_svg_graph(data: dict[str, Any]) -> str:
    nodes = data["nodes"]
    if not nodes:
        return '<div class="empty-state">No changes detected.</div>'
    node_map = {n["id"]: n for n in nodes}
    by_depth = {0: [], 1: [], 2: []}
    for n in nodes:
        by_depth.setdefault(n["depth"], []).append(n)
    coords = {}
    y_start = 50
    for depth in sorted(by_depth.keys()):
        for i, node in enumerate(by_depth[depth]):
            coords[node["id"]] = (80 + depth * 200, y_start + i * 80)
    svg_parts = [
        '<svg viewBox="0 0 600 450">',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="15" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="#9ca3af"/></marker></defs>',
    ]
    for edge in data["edges"]:
        f, t = edge["from"], edge["to"]
        if f in coords and t in coords:
            fx, fy = coords[f]
            tx, ty = coords[t]
            svg_parts.append(
                f'<path class="edge-path" data-from-depth="{node_map[f]["depth"]}" '
                f'data-to-depth="{node_map[t]["depth"]}" d="M {fx} {fy + 20} L {tx} {ty - 20}" />'
            )
    for node in nodes:
        nid = node["id"]
        x, y = coords[nid]
        short_name = node["qualified_name"].split(".")[-1][:22]
        svg_parts.append(
            f'<g class="node-group" data-depth="{node["depth"]}" onclick="selectNode(\'{nid}\')">'
            f'<g class="node {node["change"]}" transform="translate({x - 70}, {y - 20})">'
            f'<rect width="140" height="40" /><text x="12" y="18">[{node["change"].upper()}]</text>'
            f'<text x="12" y="32">{short_name}</text></g></g>'
        )
    svg_parts.append("</svg>")
    return "\n".join(svg_parts)
