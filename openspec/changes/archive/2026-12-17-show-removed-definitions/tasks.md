## 1. Extend impact analysis

- [x] 1.1 Find removed definitions in the base snapshot; verify they are labeled `removed` and `revision: base`.
- [x] 1.2 Look up callers in the `BASE` call graph for removed definitions; verify they are labeled `context` and `revision: base`.
- [x] 1.3 Implement deterministic node and edge ordering for stable JSON output.

## 2. Extend the report

- [x] 2.1 Label removed nodes and show their stored locations; add revision labels (`BASE`/`HEAD`) to the HTML details pane.
- [x] 2.2 Load the selected source from the node's revision; verify removed snippets are read from `BASE`.
- [x] 2.3 Verify the current report scenarios including regression tests for removed callers and snippets.
- [x] 2.4 Fix HTML template typos and Ensure offline operability.
