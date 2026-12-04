# Stack profile: Nix

Detect: 10 or more tracked `.nix` files.

Tools, in tab order:

- statix: Nix anti-patterns and syntax errors.

Production targets: the whole repository. statix reads `.gitignore` by default,
so it skips ignored paths. Record whether a `statix.toml` was used.

## statix

Version rule: statix has no `--version` flag. Record the version in the store
path that `nix run` builds.

Run:

```bash
nix run nixpkgs#statix -- check -o json . \
  > .scanner-report-artifacts/statix.json \
  2> .scanner-report-artifacts/statix-stderr.txt
```

statix applies the `statix.toml` at the repository root when there is one.

Never: `statix fix` or `statix single`, which rewrite files.

Exit status: 0 means clean, or a target that does not exist; 1 means it reported
something, syntax errors included, and is not a failure.

Success check: `statix-stderr.txt` holds no `config error`, and
`jq -s . statix.json` parses. The file is not one JSON document: statix writes
one after another, one per file with reports, and nothing at all when the tree
is clean.

Extract:
`jq -s '[.[] | .file as $f | .report[] | {file: $f, code, severity, note, line: .diagnostics[0].at.from.line}]'`,
then counts by `code` and the files with the most reports.

Triage:

- Code 0 is a syntax error. Validate every one under section 6 of the workflow.
- Every other code is a style or simplification hint: Low, reported as counts
  per code with example locations, not one row per report.

Known noise: code 20 (repeated keys) also fires on every
`hardware-configuration.nix` that `nixos-generate-config` writes, and on modules
that group options by topic on purpose.

Provenance: proposed 2026-12-04 from jakob1379/nix-config@a3e4708 with statix
0.5.8-unstable-2026-06-28. Unverified: the `nix run` form, because the trial ran
the same binary from the Nix store.
