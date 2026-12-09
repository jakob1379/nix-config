# Stack profile: Python

Detect: the repository root has `pyproject.toml`, `setup.py`, `setup.cfg`, or
`requirements*.txt`, or 10 or more tracked `.py` files.

Tools, in tab order:

- Skylos: security, path handling, resource management, dead code, dependencies.
- PySCN: complexity, duplication, maintainability, architecture.
- Slop Detector: broad density, inflation, churn, coverage, dependency sanity.

Production targets: inspect the repository layout. For Skylos, use the existing
subset of `src`, `scripts`, and `profiles` as the production surface. Record the
actual target list. Do not silently replace missing production targets with a
whole-repository scan.

## Skylos

Version rule: take the newest release from `https://pypi.org/pypi/skylos/json`
(`.info.version`), pin it as `--with skylos==<version>`, and record it.

Run:

```bash
uv run --no-project --with skylos==<version> skylos --trace -a src scripts profiles \
  --no-upload \
  --format json \
  --output .scanner-report-artifacts/skylos.json \
  --limit 1000
```

Adapt only for production targets that do not exist or for the executable
bootstrap method. Capture stdout and stderr. `-a` looks up the dependencies'
advisories at `api.osv.dev`, so that host must be reachable. With
`--no-project`, Skylos traces only the tests that import without the project's
dependencies.

Never: drop `--no-project`, which makes `uv run` create `.venv` and write
`uv.lock` in the scanned repository; enable uploads or external-LLM analysis.

Exit status: 0 means the scan completed, with or without findings; 2 means a
required analysis did not finish, for example when `api.osv.dev` is blocked.

Success check: exit 0, and `skylos.json` parses with an empty `analysis_errors`.

Extract: `issue_summary.by_category`, the length of each `unused_*` array, and
`jq '[(.danger, .secrets, .dependency_vulnerabilities, .quality)[] | {rule_id, severity, file, line, message}]'`.

Triage:

- `danger` and `secrets`: validate every `CRITICAL` and `HIGH` under section 6
  of the workflow.
- `dependency_vulnerabilities`: confirm the version the repository resolves is
  inside `metadata.affected_range`.
- `quality`: validate `HIGH`; the rest is Low unless corroborated.
- `unused_*`: Low unless corroborated.
- A `secrets` finding and a `quality` `SKY-L014` (hardcoded credential) at one
  `file:line` are one finding.

Known noise: in a repository with no commits, Skylos exits 2 with
`security regression unavailable` in `analysis_errors`.

## PySCN

Version rule: take the newest release from `https://pypi.org/pypi/pyscn/json`
(`.info.version`), pin it as `--with pyscn==<version>`, and record it.

Run:

```bash
uv run --no-project --with pyscn==<version> pyscn analyze --html --no-open src/
```

If `src/` does not exist, skip the run and record the scanner as unavailable for
the requested production target. Locate the report created by this exact run
under `.pyscn/reports/analyze_*.html`; do not select an older report. Copy it to
`.scanner-report-artifacts/pyscn.html` and record its original path. Capture
terminal output.

Never: drop `--no-project`, as for Skylos.

Exit status: 0 means the analysis completed.

Success check: this run wrote a new report that counts the files in `src/`.

Extract: with an HTML parser where practical, scores, complexity, duplication,
clone groups, hotspots, and architecture observations.

Triage: none recorded.

Known noise: none recorded.

## Slop Detector

Version rule: take the newest release from
`https://pypi.org/pypi/ai-slop-detector/json` (`.info.version`), pin it as
`--with ai-slop-detector==<version>`, and record it.

Run:

```bash
uv run --no-project --with ai-slop-detector==<version> slop-detector src/ \
  --json \
  --no-history \
  --read-only \
  > .scanner-report-artifacts/slop-detector.json
```

Capture stderr separately. If `src/` is absent, skip the run and record the
scanner as unavailable, as for PySCN.

Never: drop `--no-project`, as for Skylos; drop `--read-only`. Without it the
tool writes a database under the home directory. When it cannot, it analyzes no
files, and still exits 0 with `overall_status` set to `clean`.

Exit status: 0 means the run ended, even when it analyzed nothing.

Success check: the output parses as JSON and `total_files` is above 0.

Extract: project status, file counts, deficit scores, hotspot priorities, logic
density, dependency usage, coverage and churn context, and warning details.

Triage: none recorded.

Known noise: none recorded.

Provenance: tested 2026-12-04 on jakob1379/Roskilde-tunes@5c2046e with Skylos
5.10.0, PySCN 1.33.4 and ai-slop-detector 3.21.0. Unverified: the exit status of
PySCN and Slop Detector on a failed run, and Skylos `--trace` on a repository
with tests. Skylos 5.11.0 was checked on 2026-12-09 on a fixture with one
finding of each kind: the `jq` extract returned all 13 findings, and a run
before the first commit exited 2. shortcut: PySCN and Slop Detector have no
Triage; record it from the next run.
