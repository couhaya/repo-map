# impact-report Specification

## Purpose
Identifies changed definitions between two Git revisions and traces their impact through the call graph in both `HEAD` and `BASE` snapshots to help code reviewers understand the consequences of additions, modifications, and removals.

## Requirements

### Requirement: Command line interface and error handling
The CLI SHALL provide a `repo-map impact` command that accepts `--root` (package path in Git repository), `--base` (base Git revision), and `--head` (head Git revision). It SHALL support an optional `--html <path>` argument.
The command SHALL exit with:
- code 0 on success, outputting JSON to stdout;
- code 1 if a Git revision cannot be resolved or a Git error occurs;
- code 2 if arguments are invalid, or the package path is not a directory in either revision.

#### Scenario: Valid impact invocation
- **WHEN** the user executes `repo-map impact --root <pkg> --base <base> --head <head>`
- **THEN** the exit code is 0 and JSON is printed to stdout.

#### Scenario: Missing revision error
- **WHEN** the user provides an invalid commit hash to `--head`
- **THEN** the exit code is 1 and an error message is printed to stderr.

### Requirement: Definition change detection
The system SHALL compare Python source files under the package directory between `BASE` and `HEAD` snapshots directly from Git.
It SHALL detect:
- Symbols newly added in `HEAD`: `change: "added"`, `revision: "head"`, `depth: 0`.
- Symbols modified in `HEAD`: `change: "modified"`, `revision: "head"`, `depth: 0`.
- Symbols removed from `BASE`: `change: "removed"`, `revision: "base"`, `depth: 0`.

#### Scenario: Detect modified function in FastAPI
- **WHEN** a function's text differs between BASE and HEAD in FastAPI PR #14463
- **THEN** it is labeled as `modified` with `revision: "head"`.

#### Scenario: Detect removed symbol
- **WHEN** a function exists in BASE but is missing in HEAD
- **THEN** it is labeled as `removed` with `revision: "base"`.

### Requirement: Impact call graph traversal
The system SHALL trace callers of changed definitions (depth 0) up to depth 2:
- For `added` and `modified` symbols: trace callers in the `HEAD` call graph (`revision: "head"`).
- For `removed` symbols: trace callers in the `BASE` call graph (`revision: "base"`).
Nodes SHALL be assigned `change: "context"` at depth 1 and 2. Each node SHALL appear exactly once at its minimum depth.

#### Scenario: Trace impact in HEAD
- **WHEN** function A is modified and B calls A in HEAD
- **THEN** the report includes A (depth 0) and B (depth 1) from revision `head`.

#### Scenario: Trace impact in BASE for removed symbol
- **WHEN** function X is removed and Y called X in BASE
- **THEN** the report includes X (depth 0) and Y (depth 1) from revision `base`.

### Requirement: Code snippet selection
For each node, the system SHALL extract a code snippet from its respective revision:
- For `added` and `modified` nodes: the first added line in `HEAD` belonging to that definition, or the definition header if none.
- For `removed` nodes: the definition header line in `BASE`.
- For `context` nodes: the definition header line in their revision.

#### Scenario: Select modified line snippet
- **WHEN** a function is modified in HEAD
- **THEN** the snippet points to the first added line in HEAD within that function's range.

### Requirement: JSON output structure
The JSON output SHALL contain:
- `schema_version`: `1`
- `base`, `head`: full commit hashes
- `nodes`: list of nodes with `id`, `qualified_name`, `kind`, `change`, `revision`, `file`, `line`, `depth`, and `snippet`.
- `edges`: list of directed `{"from": "<caller_id>", "to": "<callee_id>"}` within the same revision.

#### Scenario: Validate JSON schema
- **WHEN** impact command succeeds
- **THEN** the output JSON contains all required fields and stable node IDs.

### Requirement: Interactive HTML report
The system SHALL generate a standalone HTML file with:
- Visual impact graph with nodes and edges.
- Textual status labels: `added`, `modified`, `removed`, `context`.
- Toggle for depth 1 and depth 2.
- Node details pane on click.

#### Scenario: Switch depth filter
- **WHEN** user clicks "Depth 1" in the HTML report
- **THEN** nodes at depth 2 are hidden from the graph.
