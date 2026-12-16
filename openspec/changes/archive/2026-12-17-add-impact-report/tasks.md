## 1. Git and Snapshot Infrastructure

- [x] 1.1 Implement Git repository discovery and POSIX path resolution.
- [x] 1.2 Implement Git object reader to fetch file content and directory trees by revision.
- [x] 1.3 Implement `parse_bytes` in `parser.py` to produce a CST from bytes.
- [x] 1.4 Extend `RepoIndex` to build from a Git revision and package path.

## 2. Change Detection and Diff Mapping

- [x] 2.1 Implement `git diff` wrapper to extract added line ranges in `HEAD` for a package.
- [x] 2.2 Implement logic to map diff lines to the most specific CST definition nodes in `HEAD` (`modified` status).
- [x] 2.3 Implement `added` and `removed` definition detection by comparing symbol tables of `BASE` and `HEAD`.
- [x] 2.4 Implement snippet selection logic (first added line in `HEAD` or definition header in `BASE`/`HEAD`).

## 3. Impact Analysis and JSON Output

- [x] 3.1 Implement caller traversal up to depth 2 in both `HEAD` and `BASE` call graphs; assign minimum depth (0, 1, or 2).
- [x] 3.2 Implement `impact` command in `cli.py` with required arguments and JSON output.
- [x] 3.3 Implement error handling for invalid revisions (exit 1) and missing package/root paths (exit 2).
- [x] 3.4 Verify JSON structure and empty diff behavior against `checks/test_impact.py`.

## 4. HTML Report Generation

- [x] 4.1 Create an autonomous HTML/CSS template for the impact report with status labels and depth toggle.
- [x] 4.2 Implement JavaScript logic for SVG graph rendering and node details interaction.
- [x] 4.3 Add `--html` option to the `impact` command to generate the report.
- [x] 4.4 Verify the full FastAPI PR #14463 scenario and removed definitions in `checks/test_impact.py`.
