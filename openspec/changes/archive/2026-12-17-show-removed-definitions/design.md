## Context

The impact report builds nodes from the snapshots named by the two Git revisions.

## Decisions

- **Call Graph Traversal**: Keep each removed definition and its location from `BASE`. Resolve all its callers using the `BASE` call graph. For `added` and `modified` definitions, resolve callers using the `HEAD` call graph. This ensures the impact matches the state of the code where the definitions exist.
- **Revision Labeling**: Assign `revision: "base"` to all nodes discovered through the BASE traversal and `revision: "head"` to all nodes from the HEAD traversal.
- **Source Selection**: Open all source snippets against their assigned revision (`BASE` or `HEAD`) using the file and line stored in the node.
- **Stable IDs**: Ensure node IDs are deterministic by sorting nodes by depth, file, line, and qualified name before assignment.
- **HTML Enhancements**: Display textual status and revision labels. Show the snippet line number and highlight it if it differs from the definition line.
