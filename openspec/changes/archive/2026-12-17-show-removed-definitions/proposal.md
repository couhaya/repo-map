## Why

Reviewers need to see removed definitions and the code that called them before a change. Using the correct revision for call graph traversal and source selection is critical for accuracy.

## What Changes

- Search for callers of removed definitions in the `BASE` call graph instead of `HEAD`.
- Read source snippets for `removed` nodes and their `BASE` context callers from the `BASE` revision.
- Enhance the HTML report to display node revisions (`BASE`/`HEAD`) and snippet line numbers.

## Capabilities

### New Capabilities

### Modified Capabilities

- `impact-report`: Update requirements for removed definition detection, call graph traversal, and snippet selection to use the correct Git revisions.

## Impact

Call graph traversal logic, snippet selection, JSON schema consistency, and HTML report visualization.
