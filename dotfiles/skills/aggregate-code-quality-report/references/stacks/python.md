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

Keep `--no-project` on every command: without it `uv run` creates `.venv` and
writes `uv.lock` in the scanned repository. Skylos then traces only the tests
that import without the project's dependencies.

Version rule: take each tool's newest release from
`https://pypi.org/pypi/<package>/json` (`.info.version`), pin it as
`--with <package>==<version>`, and record it.

## Skylos

Run the equivalent of:

```bash
uv run --no-project --with skylos skylos --trace -a src scripts profiles \
  --no-upload \
  --format json \
  --output .scanner-report-artifacts/skylos.json \
  --limit 1000
```

Adapt only for production targets that do not exist or for the executable
bootstrap method. Capture stdout and stderr. Never enable uploads or
external-LLM analysis. `-a` looks up the dependencies' advisories at
`api.osv.dev`, so that host must be reachable.

Exit status: 0 means the scan completed, with or without findings; 2 means a
required analysis did not finish, for example when `api.osv.dev` is blocked.
Success check: exit 0, and `skylos.json` parses with an empty `analysis_errors`.

## PySCN

Run:

```bash
uv run --no-project --with pyscn pyscn analyze --html --no-open src/
```

If `src/` does not exist, record the scanner as unavailable for the requested
production target rather than substituting an unrelated tree without disclosure.

Locate the report created by this exact run under
`.pyscn/reports/analyze_*.html`; do not select an older report. Copy it to
`.scanner-report-artifacts/pyscn.html` and record its original path. Capture
terminal output. Use an HTML parser where practical to extract scores,
complexity, duplication, clone groups, hotspots, and architecture observations.

Exit status: 0 means the analysis completed. Success check: this run wrote a new
report that counts the files in `src/`.

## Slop Detector

Run:

```bash
uv run --no-project --with ai-slop-detector slop-detector src/ \
  --json \
  --no-history \
  --read-only \
  > .scanner-report-artifacts/slop-detector.json
```

Capture stderr separately. If `src/` is absent, disclose the limitation rather
than silently changing scope. Confirm JSON parseability before using project
status, file counts, deficit scores, hotspot priorities, logic density,
dependency usage, coverage/churn context, or warning details.

Without `--read-only` the tool writes a database under the home directory. When
it cannot, it analyzes no files, and still exits 0 with `overall_status` set to
`clean`.

Exit status: 0 means the run ended, even when it analyzed nothing. Success
check: `total_files` is above 0.

## Provenance

Tested 2026-12-04 on jakob1379/Roskilde-tunes@5c2046e with Skylos 5.10.0, PySCN
1.33.4 and ai-slop-detector 3.21.0. Unverified: the exit status of PySCN and
Slop Detector on a failed run, and Skylos `--trace` on a repository with tests.
