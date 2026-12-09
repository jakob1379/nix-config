# Stack profile: Rust

Detect: a tracked `Cargo.toml` outside vendored paths.

Tools, in tab order:

- Clippy: Rust correctness, suspicious code, performance, complexity and style.

Production targets: every Cargo workspace with a tracked `Cargo.toml`, test
targets included, so drop results in test files before triage. Run it on a copy
of the repository, since Cargo writes `Cargo.lock` when none is tracked and
build scripts may write into the source tree. Record the file count from
`git ls-files '*.rs'`.

## Clippy

Version rule: the `channel` in the repository's `rust-toolchain.toml` or
`rust-toolchain` when it names a version or a dated nightly; otherwise the
newest stable release, from
`curl -fsS https://static.rust-lang.org/dist/channel-rust-stable.toml | sed -n '/^\[pkg.rust\]/{n;p}'`.
Pin it as `<version>` in the commands. Record `clippy-version.txt`.

Run:

```bash
: "${T:?}"
A=$PWD/.scanner-report-artifacts
export PATH=$(nix build --no-link --print-out-paths nixpkgs#rustup)/bin:$(nix build --no-link --print-out-paths 'nixpkgs#gcc^out')/bin:$PATH
export RUSTUP_HOME=$T/rustup CARGO_HOME=$T/cargo CARGO_TARGET_DIR=$T/target \
  RUSTUP_TOOLCHAIN=<version>
rustup toolchain install <version> --profile minimal --component clippy \
  > "$A/rustup-install.txt" 2>&1
cargo clippy --version > "$A/clippy-version.txt"
git ls-files -z -- ':(glob)**/Cargo.toml' \
  ':(exclude,glob)**/vendor/**' ':(exclude,glob)**/third_party/**' \
  > "$T/manifests"
mkdir "$T/src" && git archive HEAD | tar -x -C "$T/src"
cd "$T/src" || exit 1
while IFS= read -r -d '' m; do
  cargo metadata --no-deps --format-version 1 --manifest-path "$m" |
    jq -r --arg p "$T/src" '"." + (.workspace_root | ltrimstr($p))'
done < "$T/manifests" 2> "$A/cargo-metadata-stderr.txt" |
  sort -u > "$A/rust-workspaces.txt"
while IFS= read -r w; do
  if [ -f "$w/Cargo.lock" ]; then lock=--locked; else lock=; fi
  echo "== $w $lock" >&2
  (cd "$w" && cargo clippy $lock --workspace --all-targets --all-features \
    --message-format=json -- -W clippy::pedantic) |
    jq -c --arg w "$w" '. + {workspace: $w}'
  echo "== exit ${PIPESTATUS[0]}" >&2
done < "$A/rust-workspaces.txt" \
  > "$A/clippy.jsonl" 2> "$A/clippy-stderr.txt"
```

`T` is an empty directory outside the repository, and the block starts at the
repository root. `RUSTUP_TOOLCHAIN` overrides the repository's toolchain file;
record a mismatch with it. The toolchain takes about 600 MB on disk. The hosts
are `static.rust-lang.org`, `index.crates.io` and `static.crates.io`. Clippy
compiles and runs build scripts and proc macros from the dependencies, so keep
it in the sandbox. Each workspace with a tracked `Cargo.lock` is checked with
`--locked`; one without is resolved fresh, so record that. A manifest that
`cargo metadata` rejects, such as a crate excluded from its parent workspace,
appears in `cargo-metadata-stderr.txt`; list it as a limitation.
`--all-features` fails on crates with mutually exclusive features; rerun that
workspace without it and record the change. Clippy applies the repository's
`clippy.toml` and `[lints]` tables; record them.

Never: `--fix`, `cargo fix`, `cargo update`, or a run in the repository itself.

Exit status: 0 means the workspace was checked, with or without warnings. 101
means an error-level lint, a failed compile, a missing linker, or a stale
`Cargo.lock` with `--locked`. Read `clippy.jsonl` to tell them apart.

Success check: every line of `rust-workspaces.txt` has a
`{"reason":"build-finished"}` line in `clippy.jsonl` with that `workspace`. When
`success` is false, read the `error` messages: a lint code, such as
`clippy::absurd_extreme_comparisons` or a rustc lint like `arithmetic_overflow`,
is a finding, and crates that depend on that crate were not checked. An `E`
code, such as `E0308`, or none, such as ``linker `cc` not found``, means the
build failed, and the lane failed for that workspace. A missing `build-finished`
line means Cargo stopped before the build, for example on a stale `Cargo.lock`;
the reason is in `clippy-stderr.txt`.

Extract:
`jq -s '[.[] | select(.reason == "compiler-message" and .message.code != null) | .workspace as $w | .message | (.spans[] | select(.is_primary)) as $s | {code: .code.code, level, message, file: ($w + "/" + $s.file_name | ltrimstr("./")), line: $s.line_start}] | unique'`,
then counts by `code` and the files with the most results. Keep the `unique`: a
file compiled for the library and for its tests reports each result twice.

Triage:

- `error`: validate every one under section 6 of the workflow.
- `warning` outside the pedantic group: validate a representative sample.
- Pedantic: Low, reported as counts per code with example locations.
- An `E` code is a failed build, not a finding; see Success check.

Known noise: a repository that already runs Clippy with `-D warnings` in CI
reports only pedantic results. `missing_errors_doc` and
`redundant_closure_for_method_calls` are the most frequent there.

Provenance: proposed 2026-12-04 from jakob1379/waytorandr@5f69f27 with Clippy
0.1.100 and Cargo 1.100.1, using a toolchain already in the Nix store. The Run
block above was tested 2026-12-09 on a two-workspace probe repository (a root
library with a tracked `Cargo.lock`, a `tests/` target and one crates.io
dependency, and a nested binary crate with a build script and no lock) with
rustup 1.29.3 from nixpkgs on NixOS: Rust 1.99.1 and 1.100.1 installed and ran,
`RUSTUP_TOOLCHAIN` overrode a `rust-toolchain.toml` pinning 1.99.1, the
repository stayed clean, and the exit codes and `build-finished` results above
were observed for warnings only, a deny lint, `E0308`, a missing `cc`, and a
stale `Cargo.lock`. Unverified: a repository whose CI does not run Clippy, a
dated nightly, a non-NixOS host, a rejected manifest, `--all-features`
conflicts, and a repository large enough to make the 600 MB toolchain and the
build time matter.
