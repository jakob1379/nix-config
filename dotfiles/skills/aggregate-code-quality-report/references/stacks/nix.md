# Stack profile: Nix

Detect: a tracked `.nix` file, outside vendored and generated paths.

Tools, in tab order:

- statix: anti-patterns and syntax errors.
- deadnix: unused bindings, lambda arguments and patterns.
- nixf-tidy: undefined variables, duplicated attributes, unused definitions.
- nixfmt: conformance to the official Nix style (RFC 166).

Production targets: every tracked `.nix` file, excluding the vendored and
generated paths from the workflow's stack detection, written NUL-delimited to
`.scanner-report-artifacts/nix-files.txt`. statix scans `.` and skips ignored
paths itself; deadnix does not, so the other tools get the list:

```bash
git ls-files -z -- '*.nix' \
  ':(exclude,glob)**/node_modules/**' ':(exclude,glob)**/vendor/**' \
  ':(exclude,glob)**/third_party/**' ':(exclude,glob)**/dist/**' \
  ':(exclude,glob)**/build/**' \
  > .scanner-report-artifacts/nix-files.txt
mapfile -d '' -t nixfiles < .scanner-report-artifacts/nix-files.txt
```

## statix

Version rule: `nix eval --raw nixpkgs#statix.version`; record it.

Run:

```bash
nix run nixpkgs#statix -- check -o json . \
  > .scanner-report-artifacts/statix.json \
  2> .scanner-report-artifacts/statix-stderr.txt
```

It applies a root `statix.toml`; record it.

Never: `statix fix`, `statix single`.

Exit status: 0 clean; 1 reports found, not a failure.

Success check: stderr is empty and `jq -s .` parses the output. statix writes
one JSON document per file with reports, and nothing when clean.

Extract:
`jq -s '[.[] | .file as $f | .report[] | {file: $f, code, note, line: .diagnostics[0].at.from.line}]'`.

Triage: validate every code 0 (syntax error) under section 6 of the workflow.
Other codes are Low, reported as counts per code with example locations.

Known noise: code 20 (repeated keys) fires on every `hardware-configuration.nix`
that `nixos-generate-config` writes, and on modules that group options by topic
on purpose.

## deadnix

Version rule: `nix eval --raw nixpkgs#deadnix.version`; record it.

Run:

```bash
nix run nixpkgs#deadnix -- -o json -- "${nixfiles[@]}" \
  > .scanner-report-artifacts/deadnix.json \
  2> .scanner-report-artifacts/deadnix-stderr.txt
```

Never: `--edit`.

Exit status: 0 with or without findings.

Success check: stderr is empty and `jq -s .` parses the output. deadnix writes
one JSON document per file with results, and nothing when clean.

Extract: `jq -s '[.[] | .file as $f | .results[] | {file: $f, line, message}]'`.

Triage: a result without `line` is a syntax error; validate it under section 6.
Other results are Low, as counts per kind with example locations. A deadnix
result and a nixf-tidy `sema-unused-def-*` at one `file:line` are one finding.

Known noise: none seen.

## nixf-tidy

Version rule: `nix eval --raw nixpkgs#nixf.version`; record it.

Run, one file per call on stdin:

```bash
tidy=$(nix build --no-link --print-out-paths nixpkgs#nixf)/bin/nixf-tidy
while IFS= read -r -d '' f; do
  "$tidy" --variable-lookup < "$f" | jq -c --arg file "$f" '{file: $file, diagnostics: .}'
done < .scanner-report-artifacts/nix-files.txt \
  > .scanner-report-artifacts/nixf-tidy.json \
  2> .scanner-report-artifacts/nixf-tidy-stderr.txt
```

Never: apply the `fixes` in its output.

Exit status: 0 with or without findings.

Success check: stderr is empty, and the output has one parseable line per listed
file.

Extract:
`jq -s '[.[] | .file as $f | .diagnostics[] | {file: $f, sname, severity, line: (.range.lCur.line + 1), message: (reduce .args[] as $a (.message; sub("\\{\\}"; $a)))}]'`.
`severity` 1 is an error, 2 a warning.

Triage: validate every severity 1, such as `parse-*`, `sema-undefined-variable`
and `sema-duplicated-attrname`, under section 6. Severity 2 is Low, as counts
per `sname` with example locations.

Known noise: none seen.

## nixfmt

Version rule: `nix eval --raw nixpkgs#nixfmt.version`; record it.

Run, unless a tracked file names `alejandra` or `nixpkgs-fmt` as the
repository's formatter, for example in a flake `formatter`, treefmt or
pre-commit config; then record the lane as
`not applicable: formats with <tool>`:

```bash
nix run nixpkgs#nixfmt -- --check -- "${nixfiles[@]}" \
  > .scanner-report-artifacts/nixfmt-stdout.txt \
  2> .scanner-report-artifacts/nixfmt-stderr.txt
```

Never: `nixfmt` without `--check`, or `nixfmt-tree`: treefmt has no dry run.

Exit status: 0 every file is formatted; 1 a file is unformatted or does not
parse.

Success check: exit 0 or 1.

Extract: the `<file>: not formatted` lines on stderr. Any other stderr is a
parse error, which the other tools already report.

Triage: one Low finding, the count and list of unformatted files.

Known noise: none seen.

Provenance: tested 2026-12-09 on jakob1379/nix-config@38dec6d (42 files) with
the commands above: statix 0.6.0-unstable-2026-11-20 exited 1 with 20 code-20
reports; deadnix 1.3.2 found nothing, as the repository runs it in a git hook;
nixf 2.9.4 gave 2 warnings; nixfmt 1.5.0 exited 0, also run in a git hook. A
fixture confirmed deadnix ignores `.gitignore`, deadnix and nixf-tidy exit 0 on
findings, nixf-tidy lines are 0-based, and `nixfmt --check` leaves files
unchanged and exits 1 on unformatted or unparsable files. Unverified: a
`statix.toml`, the `alejandra`/`nixpkgs-fmt` skip, and a repository large enough
to hit the argument-length limit.
