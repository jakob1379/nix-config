# Stack profile: Rust

Detect: a tracked `Cargo.toml` outside vendored paths.

Tools, in tab order:

- Clippy: Rust correctness, suspicious code, performance, complexity and style.

Production targets: every Cargo workspace with a tracked `Cargo.toml`, test
targets included. Results in test code are Low: files under `tests/`, `benches/`
and `examples/` by path, and `#[cfg(test)]` modules by reading the code. Run it
on a copy of the repository, since Cargo writes `Cargo.lock` when none is
tracked and build scripts may write into the source tree. Record the file count
from `git ls-files '*.rs'`.

## Clippy

Version rule: the `channel` in the repository's `rust-toolchain.toml` or
`rust-toolchain` (TOML or plain text) when it names a version of 1.74 or newer,
or a dated nightly; otherwise the newest stable release, from
`curl -fsS https://static.rust-lang.org/dist/channel-rust-stable.toml | sed -n '/^\[pkg.rust\]/{n;s/^version = "\([^ ]*\).*/\1/p}'`.
Stop if that prints nothing. `--keep-going` needs Cargo 1.74; for an older pin,
use the newest stable and record the mismatch. Pin it as `<version>` in the
commands. Record `clippy-version.txt`.

Run:

```bash
: "${T:?}"
A=$PWD/.scanner-report-artifacts
export PATH=$(nix build --no-link --print-out-paths nixpkgs#rustup)/bin:$(nix build --no-link --print-out-paths 'nixpkgs#gcc^out')/bin:$PATH
export RUSTUP_HOME=$T/rustup CARGO_HOME=$T/cargo CARGO_TARGET_DIR=$T/target \
  HOME=$T/home RUSTUP_TOOLCHAIN=<version>
rustup toolchain install <version> --profile minimal --component clippy \
  > "$A/rustup-install.txt" 2>&1
git ls-files -z -- ':(glob)**/Cargo.toml' \
  ':(exclude,glob)**/node_modules/**' ':(exclude,glob)**/vendor/**' \
  ':(exclude,glob)**/third_party/**' ':(exclude,glob)**/dist/**' \
  ':(exclude,glob)**/build/**' \
  > "$T/manifests"
mkdir "$T/src" && git archive HEAD | tar -x -C "$T/src"
cd "$T/src" || exit 1
cargo-clippy clippy --version > "$A/clippy-version.txt"
clippy-driver -W help > "$A/clippy-lint-groups.txt"
while IFS= read -r -d '' m; do
  cargo metadata --no-deps --format-version 1 --manifest-path "$m" |
    jq -r --arg p "$(pwd -P)" '"." + (.workspace_root | ltrimstr($p))'
done < "$T/manifests" 2> "$A/cargo-metadata-stderr.txt" |
  sort -u > "$A/rust-workspaces.txt"
while IFS= read -r w; do
  if [ -f "$w/Cargo.lock" ]; then lock=--locked; else lock=; fi
  echo "== $w $lock" >&2
  (cd "$w" && cargo-clippy clippy $lock --keep-going --workspace \
    --all-targets --all-features --message-format=json \
    -- -W clippy::pedantic < /dev/null) |
    jq -cR --arg w "$w" 'fromjson? | . + {workspace: $w}'
  echo "== exit ${PIPESTATUS[0]}" >&2
done < "$A/rust-workspaces.txt" \
  > "$A/clippy.jsonl" 2> "$A/clippy-stderr.txt"
```

`T` is an absolute, empty directory outside the repository, and the block starts
at the repository root. `cargo-clippy clippy` is what `cargo clippy` runs; it
skips a repository alias named `clippy`. `RUSTUP_TOOLCHAIN` overrides the
repository's toolchain file; record a mismatch with it. For a `build.target` in
`.cargo/config.toml`, add `--target <triple>` to the install. The toolchain
takes about 600 MB on disk. The hosts are `static.rust-lang.org`,
`index.crates.io`, `static.crates.io`, and the hosts of any git dependencies or
registries and source replacements in `.cargo/config.toml`. Clippy compiles and
runs build scripts and proc macros, the repository's own and its dependencies',
and the repository's `.cargo/config.toml` can name a `rustc-wrapper` or linker
to run, so keep it in the sandbox. Each workspace with a tracked `Cargo.lock` is
checked with `--locked`; one without is resolved fresh, so record that.
`git archive` leaves out submodules and `export-ignore` paths; list any from
`git submodule status` as a limitation. A manifest that `cargo metadata`
rejects, such as a crate inside a workspace directory that is neither a member
nor excluded, appears in `cargo-metadata-stderr.txt`; list it as a limitation.
`--all-features` fails on crates with mutually exclusive features, and
`--all-targets` on benches that need nightly (`E0554`); rerun that workspace
without the flag and record the change. Clippy applies the repository's
`clippy.toml` and `#[allow]` attributes, but `-W clippy::pedantic` comes after
the `[lints.clippy]` and `[workspace.lints.clippy]` tables and overrides them
for pedantic lints; record those tables.

Never: `--fix`, `cargo fix`, `cargo update`, or a run in the repository itself.

Exit status: 0 means the workspace was checked, with or without warnings. 101
means an error-level lint, a failed compile, a missing linker, or a stale
`Cargo.lock` with `--locked`. Read `clippy.jsonl` to tell them apart.

Success check: `clippy-version.txt` reads `clippy 0.1.<minor>` with the minor
version of `<version>`, `rust-workspaces.txt` is not empty, each error in
`cargo-metadata-stderr.txt` is listed as a limitation, and every line of
`rust-workspaces.txt` has a `{"reason":"build-finished"}` line in `clippy.jsonl`
with that `workspace`. When `success` is false, read the `error` messages: a
lint code, such as `clippy::absurd_extreme_comparisons` or a rustc lint like
`arithmetic_overflow`, is a finding. An `E` code, such as `E0308`, or none, such
as ``linker `cc` not found``, means that crate failed to build. A build script
that fails for a missing system library or `pkg-config` is a failed build too.
In both cases, `--keep-going` still checks the other crates; list the crate and
the crates that depend on it as unchecked. A missing `build-finished` line means
Cargo stopped before the build, for example on a stale `Cargo.lock`; the reason
is in `clippy-stderr.txt`.

Extract:
`jq -s '[.[] | select(.reason == "compiler-message" and .message.code != null) | .workspace as $w | .message | (.spans[] | select(.is_primary)) as $s | {code: .code.code, level, message, file: ($w + "/" + $s.file_name | ltrimstr("./")), line: $s.line_start, column: $s.column_start}] | unique'`,
then counts by `code` and the files with the most results. Keep the `unique`: a
file compiled for the library and for its tests reports each result twice. A
code is pedantic when it is on the `clippy::pedantic` line of
`clippy-lint-groups.txt`, which writes `_` as `-`.

Triage:

- `error` outside the pedantic group: validate every one under section 6 of the
  workflow.
- `warning` outside the pedantic group: validate a representative sample.
- Pedantic, at any level: Low, reported as counts per code with example
  locations. `#![deny(warnings)]` in the source makes pedantic results errors. A
  pedantic code set to `allow` in `[lints.clippy]` or `[workspace.lints.clippy]`
  is suppressed by the repository: count it apart and do not report it as a
  finding.
- An `E` code is a failed build, not a finding; see Success check.

Known noise: a repository that already runs Clippy with `-D warnings` in CI
reports only pedantic results. `missing_errors_doc` and
`redundant_closure_for_method_calls` are the most frequent there.

Provenance: proposed 2026-12-04 from jakob1379/waytorandr@5f69f27 with Clippy
0.1.100 and Cargo 1.100.1, using a toolchain already in the Nix store. The Run
block above was tested 2026-12-09 on a two-workspace probe repository (a root
library with a tracked `Cargo.lock`, a `tests/` target and one crates.io
dependency, and a nested binary crate with a build script and no lock) with
rustup 1.29.3 from nixpkgs on NixOS. The Version rule resolved 1.100.1; Rust
1.99.1 and 1.100.1 installed and ran, `RUSTUP_TOOLCHAIN` overrode a
`rust-toolchain.toml` pinning 1.99.1, a symlinked `T` resolved both workspaces,
and the repository stayed clean. A second reviewer ran the block, with the PATH
line replaced, on a three-member workspace plus a nested and a rejected
manifest, and confirmed that `--keep-going` lints a crate next to one with
`E0308`, that `-W clippy::pedantic` overrides `[lints.clippy]`, and that
`#![deny(warnings)]` makes pedantic results errors. The exit codes and
`build-finished` results above were observed for warnings only, a deny lint,
`E0308`, a missing `cc`, and a stale `Cargo.lock`. A repository alias
`clippy = "version"` replaced `cargo clippy` and did not replace
`cargo-clippy clippy`. Unverified: a repository whose CI does not run Clippy, a
dated nightly, a pin older than 1.74, extra `--target`s, a non-NixOS host,
submodules, a missing system library, `--all-features` and bench conflicts,
non-JSON lines on Cargo's stdout, and a repository large enough to make the 600
MB toolchain and the build time matter.
