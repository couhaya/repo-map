## Context

The `repo-map` tool provides symbol indexing, import resolution, and an approximate call graph for Python codebases using Tree-sitter. To assist code review, the `impact` command links source-level changes between two Git revisions (`BASE` and `HEAD`) to the call graph, identifying directly added, modified, or removed definitions and their upstream callers up to depth 2 in their respective revisions.

See `proposal.md` for motivation and `specs/impact-report/spec.md` for functional requirements.

## Goals / Non-Goals

**Goals:**
- CLI command `repo-map impact --root <path> --base <base> --head <head> [--html <file>]`.
- Pure Git-based snapshot analysis: read files, diff hunks, and trees directly from Git objects.
- Identify definitions with status `added`, `modified` (in HEAD) and `removed` (from BASE), plus caller nodes with `context`.
- Traverse call graph callers up to depth 2 for both HEAD and BASE snapshots, assigning each unique node its minimum depth.
- Strict snippet selection: the first added line within the definition for added/modified nodes; definition line for context or removed nodes.
- Self-contained, offline HTML report with textual status labels, depth filter switch, and node details pane.

**Non-Goals:**
- Analyzing changes outside Python `.py` files.
- Dynamic JavaScript / external runtime analysis.

## Decisions

### 1. Git Repository and Snapshot Access
- **Discovery**: Locate the Git repository toplevel by running `git rev-parse --show-toplevel`.
- **Validation**:
  - Validate revisions using `git rev-parse --verify <rev>^{commit}`.
  - Verify that the package directory exists in at least one revision using `git ls-tree -d <rev> <rel_path>`.
- **Reading Files**: Use `git ls-tree` to discover `.py` files and `git show` to read file bytes. Parse files using Tree-sitter's `parse_bytes`.

### 2. Snapshot Indexing
- Implement `build_index_from_git` to construct separate `RepoIndex` instances for `BASE` and `HEAD` snapshots directly from Git objects.
- Maintain consistency with the existing module naming and symbol resolution rules.
- File paths are stored relative to the Git repository root.

### 3. Change Detection and Diff Mapping
- Run `git diff -U0 <base> <head>` to obtain added/modified line ranges.
- **HEAD changes**:
  - Definitions in `HEAD` absent in `BASE` are marked `added` (depth 0, revision: head).
  - Definitions in `HEAD` present in `BASE` that overlap with diff changes are marked `modified` (depth 0, revision: head).
- **BASE changes**:
  - Definitions in `BASE` absent in `HEAD` are marked `removed` (depth 0, revision: base).
- **Snippet Selection**: First added line for head-based changes; definition header for others.

### 4. Call Graph Traversal
- For `added`/`modified` nodes, trace callers in the `HEAD` call graph up to depth 2.
- For `removed` nodes, trace callers in the `BASE` call graph up to depth 2.
- Nodes are deduplicated by `(qualified_name, revision)`.
- Edges connect nodes within the same revision.

### 5. HTML Report Design
- Bundled HTML, CSS, and JS.
- Visual SVG rendering with nodes grouped by depth.
- Status labels: `[MODIFIED]`, `[ADDED]`, `[REMOVED]`, `[CONTEXT]`.
- Details pane showing qualified name, kind, status, revision, file, line, and code snippet.
