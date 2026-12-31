{ pkgs, home }:
let
  inherit (home) config;
  inherit (pkgs) lib;
  backup = config.services.restic.backups.gdrive-private;
  excludes = pkgs.writeText "restic-excludes" (lib.concatLines backup.exclude);
in
pkgs.runCommand "restic-home-excludes-test"
  {
    nativeBuildInputs = [
      pkgs.jq
      pkgs.restic
    ];
  }
  ''
    export RESTIC_REPOSITORY=$PWD/repo RESTIC_PASSWORD=test RESTIC_CACHE_DIR=$PWD/restic-cache
    root=$PWD/home
    sed "s|^${config.home.homeDirectory}/|$root/|" ${excludes} > excludes

    keep() { install -D /dev/null "$root/$1"; echo "$root/$1" >> expected; }
    drop() { install -D /dev/null "$root/$1"; }

    keep .ssh/id_ed25519
    keep .android/debug.keystore
    keep .config/app/settings.json
    keep .docker/config.json
    keep .gradle/gradle.properties
    keep .local/share/app/data.db
    keep .local/share/containers/storage/volumes/app/_data/app.db
    keep Documents/project/.env
    keep Documents/project/.git/config
    keep Documents/project/src/Cache/Store.cs
    keep Documents/venv-in-place/pyvenv.cfg
    keep Documents/venv-in-place/src/main.py

    drop .android-studio-nix/avd/phone.avd/userdata.img
    drop .android/avd/phone.avd/userdata.img
    drop .cache/app/blob
    drop .config/app/Cache/blob
    drop ".config/app/Partitions/one/Code Cache/blob"
    drop .config/chromium/component_crx_cache/blob
    drop .local/share/Trash/files/old
    drop .local/share/containers/storage/overlay/blob
    drop .npm/_cacache/blob
    drop .nuget/packages/lib/lib.dll
    drop .rustup/tmp/blob
    drop dropbox-private/stale
    drop gdrive-private/stale
    drop onedrive-seeq/stale
    drop Documents/project/.direnv/profile
    drop Documents/project/.venv/bin/python
    drop Documents/project/node_modules/pkg/index.js
    drop Documents/project/pkg/__pycache__/a.pyc
    drop Documents/project/target/debug/app
    drop Documents/venv-in-place/lib/python3.14/site-packages/lib.py
    echo "Signature: 8a477f597d28d172789f06886806bc55" > "$root/Documents/project/target/CACHEDIR.TAG"
    echo "$root/Documents/project/target/CACHEDIR.TAG" >> expected

    restic init
    restic backup ${lib.concatStringsSep " " backup.extraBackupArgs} --exclude-file=excludes "$root"
    restic ls latest --json | jq -r 'select(.type == "file") | .path' | sort > actual
    diff -u <(sort expected) actual
    touch $out
  ''
