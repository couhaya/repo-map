## Purpose

Identifies changed definitions in the HEAD revision compared to BASE and traces their impact through the HEAD call graph to help code reviewers understand the consequences of a change.

## ADDED Requirements

### Requirement: Command line interface and error handling
The CLI SHALL provide a `repo-map impact` command that accepts `--root` (package path in Git repository), `--base` (base Git revision), and `--head` (head Git revision). It SHALL support an optional `--html <path>` argument.
The command SHALL exit with:
- code 0 on success, outputting JSON to stdout;
- code 1 if a Git revision cannot be resolved (e.g., "missing-revision") or a Git error occurs;
- code 2 if arguments are invalid, `--root` is not a directory, or the package path is not a directory in either `BASE` or `HEAD`.

#### Scenario: Valid impact invocation
- **WHEN** the user executes `repo-map impact --root <pkg> --base <base> --head <head>` with valid arguments
- **THEN** the exit code is 0, stdout contains the JSON impact report, and stderr is empty.

#### Scenario: Unknown Git revision
- **WHEN** the user executes `repo-map impact --root <pkg> --base <base> --head missing-revision`
- **THEN** the exit code is 1 and stderr contains an error message.

#### Scenario: Package path not a directory
- **WHEN** the user executes `repo-map impact --root missing-package --base <base> --head <head>` where the path is not a directory in either revision
- **THEN** the exit code is 2 and stderr contains an error message.

### Requirement: Definition change detection in HEAD
The system SHALL compare Python source files under the package directory between `BASE` and `HEAD` snapshots directly from Git.
For Part 2.1, it SHALL detect changes in the `HEAD` snapshot:
- Symbols newly added in `HEAD` SHALL have `change: "added"`, `revision: "head"`, and `depth: 0`.
- Symbols present in both but modified in `HEAD` SHALL have `change: "modified"`, `revision: "head"`, and `depth: 0`.
- Changes SHALL be attributed to the most specific enclosing definition (`module`, `class`, `function`, `method`).

#### Scenario: Modified function in FastAPI
- **WHEN** comparing FastAPI revisions for PR #14463
- **THEN** `fastapi.openapi.utils.get_openapi_path` is detected with `change: "modified"`, `revision: "head"`, and `depth: 0`.

#### Scenario: Detection of added function
- **WHEN** a new function is defined in `HEAD`
- **THEN** it is included in the report with `change: "added"`, `revision: "head"`, and `depth: 0`.

### Requirement: Impact call graph traversal
The system SHALL trace callers of changed definitions (depth 0) using the `HEAD` call graph up to depth 2:
- Direct callers of depth 0 nodes SHALL be assigned `depth: 1` and `change: "context"`.
- Callers of depth 1 nodes SHALL be assigned `depth: 2` and `change: "context"`.
Each node SHALL appear exactly once at its minimum depth. Nodes from `context` SHALL have `revision: "head"`.
Call edges SHALL be directed `from` (caller) `to` (callee).

#### Scenario: FastAPI call chain traversal
- **WHEN** analyzing FastAPI PR #14463
- **THEN** `fastapi.openapi.utils.get_openapi` is included with `depth: 1`, `fastapi.applications.FastAPI.openapi` is included with `depth: 2`, with edges connecting them to the modified `get_openapi_path`.

### Requirement: Code snippet selection
For each node, the system SHALL extract a code snippet (text and 1-based line number) from its revision:
- For `added` and `modified` nodes, the snippet text SHALL be the first added line in `HEAD` belonging to that definition.
- If no added line exists or for `context` nodes, the snippet SHALL be the definition header line (`class`, `def`, or line 1 for module).

#### Scenario: Snippet for modified function
- **WHEN** a function's body is modified by changing a line
- **THEN** the node's snippet contains the 1-based line number and text of that modified line in `HEAD`.

#### Scenario: Snippet for context node
- **WHEN** a node is included as a context caller
- **THEN** its snippet text is its header line in `HEAD`.

### Requirement: JSON output structure
The JSON output SHALL contain:
- `schema_version`: `1`
- `base`, `head`: full hexadecimal commit hashes
- `nodes`: list of unique nodes with `id`, `qualified_name`, `kind`, `change`, `revision`, `file` (repo-relative with `/`), `line`, `depth`, and `snippet` (`line`, `text`).
- `edges`: list of `{"from": "<caller_id>", "to": "<callee_id>"}`.

#### Scenario: Empty diff behavior
- **WHEN** `repo-map impact` is run on two identical revisions
- **THEN** the exit code is 0 and the output JSON has empty `nodes` and `edges` lists.

#### Scenario: Package absent from working tree
- **WHEN** the package directory does not exist on disk but exists in the specified Git revisions
- **THEN** the command successfully analyzes the revisions and outputs the report.

### Requirement: Interactive HTML report
When `--html <path>` is used, the system SHALL generate a standalone HTML file that:
- Visualizes the impact graph with nodes and edges.
- Displays textual labels for each node status: `added`, `modified`, `context`.
- Provides a toggle to switch between depth 1 and depth 2.
- Shows node details on click: qualified name, file, line, status, and snippet.
- Shows an empty state message if no changes are detected.

#### Scenario: Toggle depth in report
- **WHEN** the user switches the depth selector from 2 to 1
- **THEN** depth 2 nodes and their incident edges are removed from the view.
