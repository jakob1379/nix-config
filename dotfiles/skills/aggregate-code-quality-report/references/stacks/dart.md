# Stack profile: Dart / Flutter

Detect: a tracked `pubspec.yaml` outside vendored paths.

Tools, in tab order:

- Dart analyzer: type errors, null safety, dead code, and the lint rules that
  the repository's `analysis_options.yaml` turns on.

Production targets: each package with a tracked `pubspec.yaml`, tests included,
because the analyzer checks a package as a whole. Run it on a copy of the
repository, since package resolution writes `.dart_tool/`. Record the file count
from `git ls-files '*.dart'`. Run `dart pub get` in each package directory,
unless the root `pubspec.yaml` has a `workspace:` section, which resolves every
member from the root.

## Dart analyzer

Version rule: use the Flutter version that the repository's CI pins
(`flutter-version:` in a workflow); otherwise the newest stable release in
`releases_linux.json`. Pin it as `<version>` in the archive URL. A package
without a Flutter dependency needs only the Dart SDK. Record `dart --version`.

Run:

```bash
R=https://storage.googleapis.com/flutter_infra_release/releases
curl -sS $R/releases_linux.json -o "$T/releases.json"
curl -sS -o "$T/flutter.tar.xz" "$R/stable/linux/flutter_linux_<version>-stable.tar.xz"
sha256sum "$T/flutter.tar.xz"
tar -xJf "$T/flutter.tar.xz" -C "$T" --exclude=flutter/bin/cache/artifacts \
  --exclude=flutter/.git --exclude=flutter/examples --exclude=flutter/dev
mkdir "$T/src" && git archive HEAD | tar -x -C "$T/src"
export FLUTTER_ROOT=$T/flutter PUB_CACHE=$T/pub-cache HOME=$T/home \
  PATH=$T/flutter/bin/cache/dart-sdk/bin:$PATH
cd "$T/src" && dart --disable-analytics
if [ -f pubspec.lock ]; then dart pub get --enforce-lockfile; else dart pub get; fi
dart analyze --no-plugins --fatal-warnings --format=json \
  > dart-analyze.json 2> dart-analyze-stderr.txt
```

`T` is an empty directory outside the repository. The SDK archive is about 1.5
GB and its extracted part about 1.1 GB. Check the archive against the `sha256`
in `releases_linux.json` before extracting it. Copy both output files to
`.scanner-report-artifacts/`. The hosts are `storage.googleapis.com` and
`pub.dev`. Without a `pubspec.lock`, record that dependencies were resolved
fresh.

Analyzer plugins listed under `plugins:` in `analysis_options.yaml` are code
from pub.dev or a local path, and `dart analyze` runs them. `--no-plugins` turns
them off; it exists from Dart 3.12. On an older SDK, drop the flag, and if any
`analysis_options.yaml` in the copy has a `plugins:` section, do not run the
analyzer: mark the lane failed with that reason. Record configured plugins as
configured, not run.

Never: `dart fix --apply`, `dart format` without `--output=none`, or
`dart analyze` with plugins on.

Exit status: 0 means no errors and no warnings, infos and hints may be present;
2 means warnings were found; 3 means errors were found. 2 and 3 are findings,
not failures, when the JSON parses. 1 appears only with `--fatal-infos`. 4 means
the analysis server crashed and is a failure, as is any other code.

Success check: `dart-analyze.json` parses and has a `diagnostics` array, and
`dart pub get` exited 0. Without a resolved package every import is an error.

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
without a workspace, `--no-plugins` (read from the Dart 3.12 to 3.14 source, not
run), and `nix run nixpkgs#flutter` as the way to get the SDK.
