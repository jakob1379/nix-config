# Stack profile: Dart / Flutter

Detect: a tracked `pubspec.yaml` outside vendored paths.

Tools, in tab order:

- Dart analyzer: type errors, null safety, dead code, and the lint rules that
  the repository's `analysis_options.yaml` turns on.

Production targets: each package with a tracked `pubspec.yaml`, tests included,
because the analyzer checks a package as a whole. Run it on a copy of the
repository, since package resolution writes `.dart_tool/`. Record the file count
from `git ls-files '*.dart'`.

## Dart analyzer

Version rule: use the Flutter version that the repository's CI pins
(`flutter-version:` in a workflow); otherwise the newest stable release in
`releases_linux.json`. Its `dart_sdk_version` must be 3.12 or newer, since older
SDKs cannot turn analyzer plugins off; for an older CI pin, use the newest
stable release and record the mismatch. Pin it as `<version>` in the archive
URL. A package without a Flutter dependency needs only the Dart SDK. Record
`dart --version`.

Run:

```bash
: "${T:?}"
A=$PWD/.scanner-report-artifacts
R=https://storage.googleapis.com/flutter_infra_release/releases
curl -fsS $R/releases_linux.json -o "$T/releases.json"
curl -fsS -o "$T/flutter.tar.xz" "$R/stable/linux/flutter_linux_<version>-stable.tar.xz"
sha256sum "$T/flutter.tar.xz"
tar -xJf "$T/flutter.tar.xz" -C "$T" --exclude=flutter/bin/cache/artifacts \
  --exclude=flutter/.git --exclude=flutter/examples --exclude=flutter/dev
git ls-files -z -- ':(glob)**/pubspec.yaml' > "$T/pubspecs"
mkdir "$T/src" && git archive HEAD | tar -x -C "$T/src"
find "$T/src" -type l -print -delete > "$A/dart-removed-symlinks.txt"
export FLUTTER_ROOT=$T/flutter PUB_CACHE=$T/pub-cache HOME=$T/home \
  PATH=$T/flutter/bin/cache/dart-sdk/bin:$PATH
cd "$T/src" || exit 1
dart --disable-analytics
while IFS= read -r -d '' p; do
  d=$(dirname "$p")
  if [ -f "$d/pubspec.lock" ]; then lock=--enforce-lockfile; else lock=; fi
  echo "== $d $lock"
  dart pub get $lock --directory="$d" || echo "== FAILED $d"
done < "$T/pubspecs" > "$A/dart-pub-get.txt" 2>&1
dart analyze --no-plugins --format=json \
  > "$A/dart-analyze.json" 2> "$A/dart-analyze-stderr.txt"
```

`T` is an empty directory outside the repository, and the block starts at the
repository root. The SDK archive is about 1.5 GB and its extracted part about
1.1 GB. Before extracting it, compare the printed hash with the `sha256` of the
release's `archive` entry in `releases.json`. The hosts are
`storage.googleapis.com` and `pub.dev`. Skip pubspecs under vendored paths. Each
package is resolved in its own directory; in a pub workspace a member resolves
from the root, which is harmless. A package without a `pubspec.lock` is resolved
fresh; record that. Symlinks are deleted from the copy so that pub and the
analyzer cannot write through them; list them as a limitation when
`dart-removed-symlinks.txt` is not empty.

Analyzer plugins listed under `plugins:` in `analysis_options.yaml`, directly or
through `include:`, are code from pub.dev or a local path, and `dart analyze`
runs them. `--no-plugins` turns them off. Record configured plugins as
configured, not run.

Never: `dart fix --apply`, `dart format` without `--output=none`, or
`dart analyze` with plugins on.

Exit status: 0 means no errors and no warnings, infos and hints may be present;
2 means warnings were found; 3 means errors were found. 2 and 3 are findings,
not failures, when the JSON parses. 1 appears only with `--fatal-infos`. 4 means
the analysis server crashed and is a failure, as is any other code.

Success check: `dart-analyze.json` parses and has a `diagnostics` array, and
`dart-pub-get.txt` has no `== FAILED` line. Without a resolved package every
import is an error.

Extract: counts by `severity` (`ERROR`, `WARNING`, `INFO`, and `HINT` from Dart
3.14) and by `code`. Each diagnostic has `severity`, `type` (may be null),
`code`, `problemMessage` and `location` with `file` and `range.start.line`.
`location.file` is an absolute path under `$T/src`; strip that prefix.

Triage:

- `ERROR` and `WARNING`: validate every one under section 6 of the workflow.
- `INFO` and `HINT`: Low unless corroborated. Most are lints.
- `uri_does_not_exist` or `uri_has_not_been_generated` on a generated file that
  git ignores (`*.g.dart`, `*.freezed.dart`, Flutter l10n output) is a missing
  build step, not a finding. Report it once as a Low limitation.
- A clean result says nothing about logic. Read the code for that.

Known noise: none recorded; the trial repository gave 0 diagnostics, and its CI
runs the same analyzer.

Provenance: proposed 2026-12-04 from jakob1379/pacify@0d8ff46 with Dart 3.10.1
from Flutter 3.38.3. Three probe files checked the exit codes. Unverified: a
Dart package without Flutter, a repository without a lockfile, several packages
without a workspace, a CI pin older than Dart 3.12, `--no-plugins` (read from
the Dart 3.12 to 3.14 source, not run), the rewritten Run block as a whole, and
`nix run nixpkgs#flutter` as the way to get the SDK.
