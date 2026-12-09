# Stack profile: Nix

Detect: a tracked `.nix` file, outside vendored and generated paths.

Tools, in tab order:

- statix: anti-patterns and syntax errors.
- deadnix: unused bindings, lambda arguments and patterns.
- nixf-tidy: undefined variables, duplicated attributes, unused definitions.

Production targets: every tracked `.nix` file, excluding the vendored and
generated paths from the workflow's stack detection, written NUL-delimited to
`.scanner-report-artifacts/nix-files.txt`. statix scans `.` and skips ignored
paths itself; deadnix does not, so it and nixf-tidy get the list:

```bash
git ls-files -z -- '*.nix' \
  ':(exclude,glob)**/node_modules/**' ':(exclude,glob)**/vendor/**' \
  ':(exclude,glob)**/third_party/**' ':(exclude,glob)**/dist/**' \
  ':(exclude,glob)**/build/**' \
  > .scanner-report-artifacts/nix-files.txt
```

Version rule: `nix eval --raw nixpkgs#<attr>.version` for `statix`, `deadnix`
and `nixf`; record each.

Never: `statix fix`, `statix single`, `deadnix --edit`.

Success check, all three: stderr is empty and `jq -s .` parses the output.
statix and deadnix write one JSON document per file with results, and nothing
when clean.

## statix

```bash
nix run nixpkgs#statix -- check -o json . \
  > .scanner-report-artifacts/statix.json \
  2> .scanner-report-artifacts/statix-stderr.txt
```

Exit status: 0 clean, 1 reports found. It applies a root `statix.toml`; record
it.

Extract:
`jq -s '[.[] | .file as $f | .report[] | {file: $f, code, note, line: .diagnostics[0].at.from.line}]'`.

## deadnix

```bash
mapfile -d '' -t nixfiles < .scanner-report-artifacts/nix-files.txt
nix run nixpkgs#deadnix -- -o json -- "${nixfiles[@]}" \
  > .scanner-report-artifacts/deadnix.json \
  2> .scanner-report-artifacts/deadnix-stderr.txt
```

Exit status: 0 with or without findings.

Extract: `jq -s '[.[] | .file as $f | .results[] | {file: $f, line, message}]'`.
A result without `line` is a syntax error.

## nixf-tidy

It reads one file on stdin, so loop:

```bash
tidy=$(nix build --no-link --print-out-paths nixpkgs#nixf)/bin/nixf-tidy
while IFS= read -r -d '' f; do
  "$tidy" --variable-lookup < "$f" | jq -c --arg file "$f" '{file: $file, diagnostics: .}'
done < .scanner-report-artifacts/nix-files.txt \
  > .scanner-report-artifacts/nixf-tidy.json \
  2> .scanner-report-artifacts/nixf-tidy-stderr.txt
```

Exit status: 0 with or without findings. Success check also: one line per listed
file.

Extract:
`jq -s '[.[] | .file as $f | .diagnostics[] | {file: $f, sname, severity, line: (.range.lCur.line + 1), message: (reduce .args[] as $a (.message; sub("\\{\\}"; $a)))}]'`.
`severity` 1 is an error, 2 a warning.

## Triage

- Validate under section 6 of the workflow every syntax error (statix code 0,
  deadnix results without `line`, nixf-tidy `parse-*`) and every nixf-tidy
  severity 1, such as `sema-undefined-variable` and `sema-duplicated-attrname`.
- Everything else is Low, reported as counts per code with example locations.
- deadnix and nixf-tidy `sema-unused-def-*` at one `file:line` are one finding.

Known noise: statix code 20 (repeated keys) fires on every
`hardware-configuration.nix` that `nixos-generate-config` writes, and on modules
that group options by topic on purpose.

Provenance: tested 2026-12-09 on jakob1379/nix-config@38dec6d (42 files) with
the commands above: statix 0.6.0-unstable-2026-11-20 exited 1 with 20 code-20
reports; deadnix 1.3.2 found nothing, as the repository runs it in a git hook;
nixf 2.9.4 gave 2 warnings. A fixture confirmed deadnix ignores `.gitignore`,
both exit 0 on findings, and nixf-tidy lines are 0-based. Unverified: a
`statix.toml`, and a repository large enough to hit the argument-length limit.
