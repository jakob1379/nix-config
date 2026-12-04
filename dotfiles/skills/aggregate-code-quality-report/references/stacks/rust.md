# Stack profile: Rust

Detect: a tracked `Cargo.toml` outside vendored paths, or 10 or more tracked
`.rs` files.

Tools, in tab order:

- Clippy: Rust correctness, suspicious code, performance, complexity and style.

Production targets: the whole Cargo workspace. Test targets are included, so
drop results in test files before triage.

## Clippy

Version rule: `cargo clippy --version`; record it. The repository's
`rust-toolchain.toml` or its Nix dev shell may pin one.

Needs `cargo`, `clippy-driver`, `rustc` and a C linker on `PATH`. Clippy
downloads the locked dependencies from `index.crates.io` and `static.crates.io`,
and runs their build scripts, so keep it in the sandbox.

Run, with the build output outside the repository:

```bash
CARGO_HOME="$TMPDIR/cargo" CARGO_TARGET_DIR="$TMPDIR/cargo-target" \
  cargo clippy --locked --workspace --all-targets --all-features \
  --message-format=json -- -W clippy::pedantic \
  > .scanner-report-artifacts/clippy.jsonl \
  2> .scanner-report-artifacts/clippy-stderr.txt
```

Never: `--fix`, or a command without `--locked`, which may rewrite `Cargo.lock`.

Exit status: 0 means the build finished, with or without warnings; 101 means an
error-level lint or a failed compile. A missing linker also exits 101.

Success check: the last line of `clippy.jsonl` is
`{"reason":"build-finished","success":true}`. When `success` is false, read the
`error` messages. A code that starts with `clippy::` is a finding, and crates
that depend on that crate were not checked. Any other code, or none, means the
build failed, and the lane failed with it.

Extract:
`jq -s '[.[] | select(.reason == "compiler-message" and .message.code != null) | .message | (.spans[] | select(.is_primary)) as $s | {code: .code.code, level, message, file: $s.file_name, line: $s.line_start}] | unique'`,
then counts by `code` and the files with the most results. Keep the `unique`: a
file compiled for the library and for its tests reports each result twice.

Triage:

- `error`: validate every one under section 6 of the workflow.
- `warning` outside the pedantic group: validate a representative sample.
- Pedantic: Low, reported as counts per code with example locations.

Known noise: a repository that already runs Clippy with `-D warnings` in CI
reports only pedantic results. `missing_errors_doc` and
`redundant_closure_for_method_calls` are the most frequent there.

Provenance: proposed 2026-12-04 from jakob1379/waytorandr@5f69f27 with Clippy
0.1.100 and Cargo 1.100.1. The failure codes come from a small test crate. The
trial used a toolchain already in the Nix store. Unverified: a repository whose
CI does not run Clippy.
