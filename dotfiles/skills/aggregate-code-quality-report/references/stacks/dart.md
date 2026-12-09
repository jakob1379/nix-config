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
cd "$T/src" && dart --disable-analytics && dart pub get --enforce-lockfile
dart analyze --format=json > dart-analyze.json 2> dart-analyze-stderr.txt
```

`T` is an empty directory outside the repository. The SDK archive is about 1.5
GB and its extracted part about 1.1 GB. Check the archive against the `sha256`
in `releases_linux.json` before extracting it. Copy both output files to
`.scanner-report-artifacts/`. The hosts are `storage.googleapis.com` and
`pub.dev`.

Never: `dart fix --apply`, or `dart format` without `--output=none`.

Exit status: 0 means no errors and no warnings, infos may be present; 2 means
warnings were found; 3 means errors were found. 2 and 3 are findings, not
failures, when the JSON parses.

Success check: `dart-analyze.json` parses and has a `diagnostics` array, and
`dart pub get` exited 0. Without a resolved package every import is an error.

Extract: counts by `severity` (`ERROR`, `WARNING`, `INFO`) and by `code`. Each
diagnostic has `severity`, `type`, `code`, `problemMessage` and `location` with
`file` and `range.start.line`.

Triage:

- `ERROR` and `WARNING`: validate every one under section 6 of the workflow.
- `INFO`: Low unless corroborated. Most are lints.
- A clean result says nothing about logic. Read the code for that.

Known noise: none recorded; the trial repository gave 0 diagnostics, and its CI
runs the same analyzer.

Provenance: proposed 2026-12-04 from jakob1379/pacify@0d8ff46 with Dart 3.10.1
from Flutter 3.38.3. Three probe files checked the exit codes. Unverified: a
Dart package without Flutter, a repository without a lockfile, and
`nix run nixpkgs#flutter` as the way to get the SDK.
