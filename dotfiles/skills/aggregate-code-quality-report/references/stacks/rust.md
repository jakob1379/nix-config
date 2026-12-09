# Stack profile: Rust

Detect: a tracked `Cargo.toml` outside vendored paths.

Tools, in tab order:

- Clippy: Rust correctness, suspicious code, performance, complexity and style.

Production targets: every Cargo workspace with a tracked `Cargo.toml`, test
targets included. Run it on a copy of `HEAD`, since Cargo writes `Cargo.lock`
when none is tracked and build scripts may write into the source tree;
uncommitted changes are not scanned, so record a dirty tree. Record the file
count from `git ls-files '*.rs'`.

## Clippy

Version rule: the `channel` in the repository's `rust-toolchain.toml` or
`rust-toolchain` (TOML or plain text) when it names a version of 1.74 or newer,
or a dated nightly; otherwise the newest stable release, from:

```bash
curl -fsS https://static.rust-lang.org/dist/channel-rust-stable.toml \
    | sed -n '/^\[pkg.rust\]/{n;s/^version = "\([^ ]*\).*/\1/p}'
```

Stop if that prints nothing. `--keep-going` needs Cargo 1.74; for an older pin,
use the newest stable and record the mismatch. Pin it as `<version>` in the
commands. Record `clippy-version.txt`.

Run:

```bash
: "${T:?}"
A=$PWD/.scanner-report-artifacts
rustup=$(nix build --no-link --print-out-paths nixpkgs#rustup) || exit 1
gcc=$(nix build --no-link --print-out-paths 'nixpkgs#gcc^out') || exit 1
export PATH=$rustup/bin:$gcc/bin:$PATH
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
clippy-driver -W help > "$A/clippy-lints.txt"
src=$(pwd -P)
while IFS= read -r -d '' m; do
	cargo metadata --no-deps --format-version 1 --manifest-path "$m" \
	    | jq -r --arg p "$src" '"." + (.workspace_root | ltrimstr($p))'
done < "$T/manifests" 2> "$A/cargo-metadata-stderr.txt" \
    | sort -u > "$A/rust-workspaces.txt"
while IFS= read -r w; do
	lock=()
	if [[ -f $w/Cargo.lock ]]; then
		lock=(--locked)
	fi
	echo "== $w ${lock[*]}" >&2
	(cd "$w" && cargo-clippy clippy "${lock[@]}" --keep-going --workspace \
		--all-targets --all-features --message-format=json \
		-- -W clippy::pedantic < /dev/null) \
	    | jq -cR --arg w "$w" 'fromjson? | . + {workspace: $w}'
	echo "== exit ${PIPESTATUS[0]}" >&2
done < "$A/rust-workspaces.txt" \
	> "$A/clippy.jsonl" 2> "$A/clippy-stderr.txt"
```

`T` is an absolute, empty directory outside the repository, and the block starts
at the repository root. `cargo-clippy clippy` is what `cargo clippy` runs; it
skips a repository alias named `clippy`. `RUSTUP_TOOLCHAIN` overrides the
repository's toolchain file, and a nested workspace's own; record each mismatch.
For a `build.target` in `.cargo/config.toml`, add `--target <triple>` to the
install. The toolchain takes about 600 MB on disk. The hosts are
`static.rust-lang.org`, `index.crates.io`, `static.crates.io`, and the hosts of
any git dependencies or registries and source replacements in
`.cargo/config.toml`. Clippy compiles and runs build scripts and proc macros,
the repository's own and its dependencies', and the repository's
`.cargo/config.toml` can name a `rustc-wrapper` or linker to run, so keep it in
the sandbox. Each workspace with a tracked `Cargo.lock` is checked with
`--locked`; one without is resolved fresh, so record that. `git archive` leaves
out submodules and `export-ignore` paths; list any from `git submodule status`
as a limitation. A manifest that `cargo metadata` rejects, such as a crate
inside a workspace directory that is neither a member nor excluded, appears in
`cargo-metadata-stderr.txt`; list it as a limitation. `--all-features` fails on
crates with mutually exclusive features, and `--all-targets` on benches that
need nightly (`E0554`). Then run the loop body again for that workspace alone,
appending (`>>`) to `clippy.jsonl` and `clippy-stderr.txt`, without
`--all-features`, or with `--lib --bins --tests --examples` for `--all-targets`,
and record the change. Clippy applies the repository's `clippy.toml` and
`#[allow]` attributes, but `-W clippy::pedantic` comes after the
`[lints.clippy]` and `[workspace.lints.clippy]` tables and overrides them for
pedantic lints; record those tables.

Never: `--fix`, `cargo fix`, `cargo update`, or a run in the repository itself.

Exit status: 0 means the workspace was checked, with or without warnings. 101
means an error-level lint, a failed compile, a missing linker, or a stale
`Cargo.lock` with `--locked`. Read `clippy.jsonl` to tell them apart.

Success check: `clippy-version.txt` reads `clippy 0.1.<minor>` with the minor
version of `<version>`, or `clippy 0.1.<n>-nightly` for a dated nightly (record
`<n>`), `rust-workspaces.txt` is not empty, each error in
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

```bash
jq -s '[.[]
	| select(.reason == "compiler-message" and .message.code != null)
	| .workspace as $w | .message | (.spans[] | select(.is_primary)) as $s
	| {code: .code.code, level, message, line: $s.line_start,
		file: ($w + "/" + $s.file_name | ltrimstr("./")),
		column: $s.column_start}] | unique' .scanner-report-artifacts/clippy.jsonl
```

Then counts by `code` and the files with the most results. Keep the `unique`: a
file compiled for the library and for its tests reports each result twice.
Triage uses each code's default level, not the reported `level`, which
`#![deny(warnings)]` or `-D warnings` raises: it is the second column of the
line in `clippy-lints.txt` whose first column is the code with `_` written as
`-`, for example `awk -v c=clippy::must-use-candidate '$1 == c {print $2}'`.

Triage:

- Test code: Low, whatever the level. That is files under `tests/`, `benches/`
  and `examples/` by path, and `#[cfg(test)]` modules by reading the code.
- Default `deny`: validate every one under section 6 of the workflow.
- Default `warn`: validate a representative sample.
- Default `allow`, which covers the pedantic group: Low, reported as counts per
  code with example locations. A code the repository sets to `allow` in
  `[lints.clippy]` or `[workspace.lints.clippy]` is suppressed by the
  repository: count it apart and do not report it as a finding.
- An `E` code is a failed build, not a finding; see Success check.

Known noise: on a repository that already runs Clippy with `-D warnings` in CI,
the pedantic `missing_errors_doc` and `redundant_closure_for_method_calls`
dominate.

Provenance: proposed 2026-12-04 from jakob1379/waytorandr@5f69f27 with Clippy
0.1.100. Tested 2026-12-09 with the Run block above, rustup 1.29.3 from nixpkgs
on NixOS and Rust 1.99.1 and 1.100.1, on probe repositories: a root library with
a lock, tests and a crates.io dependency, a nested crate with a build script and
no lock, a three-member workspace, and a rejected manifest. Observed: the
Version rule, the toolchain-file override, a symlinked `T`, a clean repository
afterwards, the exit codes and `build-finished` results for warnings, a deny
lint, `E0308`, a missing `cc` and a stale lock, `--keep-going` past `E0308`,
`-W clippy::pedantic` overriding `[lints.clippy]`, `#![deny(warnings)]` raising
levels, and `cargo-clippy clippy` skipping a `clippy` alias. The bash blocks
pass ShellCheck 0.11.0 and ysap-lint `c112a1d`, the shell profile's tools.
Unverified: a repository whose CI does not run Clippy, a dated nightly, a pin
older than 1.74, extra `--target`s, a non-NixOS host, submodules, a missing
system library, `--all-features` and bench conflicts, non-JSON lines on Cargo's
stdout, and a large repository.
