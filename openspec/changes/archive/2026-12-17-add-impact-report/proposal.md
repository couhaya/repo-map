## Why

Code reviewers need to understand how changes in definitions affect the rest of the codebase. The `impact` command automates the identification of changed definitions and their callers, providing a structured graph and a visual HTML report to facilitate safer and faster reviews.

## What Changes

- Add `repo-map impact` command to analyze changes between two Git revisions (`--base` and `--head`).
- Implement Git-aware indexing to process code snapshots directly from the repository without relying on the current working copy.
- Detect `added` and `modified` definitions in `HEAD` by comparing `BASE` and `HEAD` snapshots.
- Trace impact by finding direct (depth 1) and indirect (depth 2) callers of changed definitions in the `HEAD` call graph.
- Output the impact graph in a machine-readable JSON format.
- Generate an autonomous HTML report for interactive exploration of the impact graph.

## Capabilities

### New Capabilities
- `impact-report`: Compare two Git revisions, identify changed symbols in `HEAD`, and trace their callers up to depth 2 in both JSON and HTML formats.

### Modified Capabilities
- (None)

## Impact

- `src/repo_map/cli.py`: Added `impact` sub-command and handler.
- `src/repo_map/index.py`: Enhanced to support building from Git revisions and finding callers across snapshots.
- `src/repo_map/parser.py`: Added support for parsing source bytes from Git.
- `src/repo_map/model.py`: Minor extensions to support change status and depth in symbols.
- New module for HTML report generation.
