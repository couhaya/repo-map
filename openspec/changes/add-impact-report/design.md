## Context

The `repo-map` tool provides symbol indexing, import resolution, and an approximate call graph for Python codebases using Tree-sitter. To assist code review, the `impact` command links source-level changes between two Git revisions (`BASE` and `HEAD`) to the call graph, identifying directly added or modified definitions and their upstream callers up to depth 2.

See `proposal.md` for motivation and `specs/impact-report/spec.md` for functional requirements.

## Goals / Non-Goals

**Goals:**
- CLI command `repo-map impact --root <path> --base <base> --head <head> [--html <file>]`.
- Pure Git-based snapshot analysis: read files, diff hunks, and trees directly from Git objects, allowing analysis even when files do not exist in the working tree.
- Identify definitions with status `added`, `modified`, and caller nodes with `context`.
- Traverse call graph callers up to depth 2, assigning each unique node its minimum depth (0, 1, or 2).
- Strict snippet selection: the first added line within the definition for added/modified nodes; definition line for context or when no added line exists.
- Self-contained, offline HTML report with textual status labels, depth filter switch (1 / 2), and node details pane.

**Non-Goals:**
- Analyzing changes outside Python `.py` files.
- Implementing part 2.2's `removed` definition callers in this phase (part 2.1 targets HEAD changes and callers; architecture leaves clear extension points).
- Dynamic JavaScript / external runtime analysis.

## Decisions

### 1. Git Repository and Snapshot Access
- **Discovery**: Locate the Git repository toplevel by running `git rev-parse --show-toplevel`.
- **Package Path**: Convert `--root` to a POSIX path relative to the Git repository root (e.g., `fastapi/fastapi` or `pkg`).
- **Validation**:
  - Validate revisions using `git rev-parse --verify <rev>^{commit}`. If a revision cannot be resolved, exit with code 1.
  - Verify that the package directory exists in at least one revision using `git ls-tree -d <rev> <rel_path>`. If absent in both, exit with code 2.
- **Reading Files**: Use `git ls-tree -r --name-only <rev> -- <rel_path>` to discover `.py` files, and `git show <rev>:<file>` to read file bytes. Parse files using Tree-sitter's `parse_bytes`.

### 2. Snapshot Indexing
- Extend `RepoIndex` or provide `RepoIndex.build_from_git(git_repo, revision, root_rel_path)` to construct an index from a Git commit without relying on the working directory filesystem.
- All file paths in symbols and references are stored relative to the Git repository root with forward slashes `/`.
- For Part 2.1, all nodes in the report are sourced from the `HEAD` revision.

### 3. Change Detection and Diff Mapping
- Run `git diff -U0 <base> <head> -- <rel_path>` to obtain changed line ranges and added lines in `HEAD`.
- For each modified file in `HEAD`, map diff line ranges to CST syntax nodes:
  - Match each changed line to the most specific enclosing definition (`method`, `function`, `class`, or `module`).
  - Definitions present in `HEAD` but absent in `BASE` are marked `added` (depth 0).
  - Definitions present in both that contain diff modifications are marked `modified` (depth 0).
  - Duplicate definitions with the same name (e.g., conditional `if/else` definitions) are identified by their distinct start line. Only the definition whose line range overlaps with the diff is marked `modified`.
- **Snippet Selection**:
  - For `added` and `modified` nodes: find the first added line in the diff hunk belonging to the definition's line range. Use that line's 1-based number and strip trailing newline.
  - If no added line exists (e.g., deletion-only hunk) or for `context` nodes: use the line of the definition (`def` or `class` line, or line 1 for module) and its exact line text.

### 4. Call Graph Traversal and Impact Tracing
- From the set of depth 0 changed nodes in `HEAD`, query incoming call edges (`callers`) in the `HEAD` call graph.
- Immediate callers of depth 0 nodes get `depth = 1` and `change = "context"`.
- Immediate callers of depth 1 nodes get `depth = 2` and `change = "context"`.
- Deduplication: every node has a unique `id`. If a node appears at multiple depths, it is assigned the lowest depth.
- Edges: include all edges `caller -> callee` between nodes present in the report.

### 5. HTML Report Design and Textual Mockup
- The HTML file is completely standalone: HTML, CSS, and JavaScript are bundled into a single document without external network calls (`file://` compatible).
- **Layout**:
    - **Header**: BASE & HEAD hashes, total stats (nodes count, edges count).
    - **Controls**: Depth filter toggle buttons (`Depth: 1`, `Depth: 2`).
    - **Main Container (Split View)**:
        - **Left (Graph View)**: Interactive SVG rendering with nodes grouped by depth.
        - Every node features a clear textual status badge: `[MODIFIED]`, `[ADDED]`, `[CONTEXT]`.
        - **Right (Inspector / Details Pane)**:
            - Selected symbol qualified name
            - Change status badge and kind
            - Revision (`head`)
            - Source file and definition line
            - Snippet line and code block.
    - **Empty State**: Friendly banner when diff has no changes in the package.

#### Textual Mockup of the HTML Report:

```text
+-------------------------------------------------------------------------------------------------------+
|  REPO-MAP IMPACT REPORT                                                                               |
|  Base: 6ab68c62 (BASE)  ->  Head: 08dad5c6 (HEAD)  |  Package: fastapi/fastapi                        |
+-------------------------------------------------------------------------------------------------------+
|  [ Controls ]                                                                                         |
|  Depth Filter: [ (1) Direct Callers ] [*(2) All Callers (up to 2)*]      Nodes: 3  |  Edges: 2         |
+---------------------------------------------------+---------------------------------------------------+
|  IMPACT GRAPH                                     |  SELECTED NODE DETAILS                            |
|                                                   |                                                   |
|  +---------------------------------------------+  |  Qualified Name:                                  |
|  | [CONTEXT] (depth 2)                         |  |  fastapi.openapi.utils.get_openapi_path           |
|  | fastapi.applications.FastAPI.openapi        |  |                                                   |
|  +---------------------------------------------+  |  Kind:     function                               |
|                         |                         |  Status:   [MODIFIED]                             |
|                         v (calls)                 |  Revision: head                                   |
|  +---------------------------------------------+  |  File:     fastapi/openapi/utils.py               |
|  | [CONTEXT] (depth 1)                         |  |  Line:     381                                    |
|  | fastapi.openapi.utils.get_openapi           |  |                                                   |
|  +---------------------------------------------+  |  Snippet Location: Line 384 (differs from line 381)|
|                         |                         |                                                   |
|                         v (calls)                 |  Snippet:                                         |
|  +---------------------------------------------+  |  +---------------------------------------------+  |
|  | [MODIFIED] (depth 0)                        |  |  | 384: flat_dependant = get_flat_dependant(   |  |
|  | fastapi.openapi.utils.get_openapi_path      |  |  |          dependant, skip_repeats=True       |  |
|  +---------------------------------------------+  |  +---------------------------------------------+  |
|                                                   |                                                   |
+---------------------------------------------------+---------------------------------------------------+
```

## Risks / Trade-offs

- **[Risk] Working tree differs from Git revisions or package directory is missing on disk.**
    → *Mitigation*: Strictly read file trees and contents using `git ls-tree` and `git show` by commit hash.
- **[Risk] Duplicate symbol definitions in conditional blocks (e.g. `if/else`).**
    → *Mitigation*: Distinguish nodes by their CST source coordinates (file and start line).
- **[Risk] Complex browser dependencies for graph visualization.**
    → *Mitigation*: Use native vanilla JavaScript and SVG vector rendering.
