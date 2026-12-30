{
  config,
  pkgs,
  lib,
  system,
  inputs,
  ...
}:

let
  packageSets = import ../modules/package-sets.nix {
    inherit
      pkgs
      lib
      system
      inputs
      ;
    gui = config.customPackages.gui.enable;
  };

  btopRocm = pkgs.btop.override {
    rocmSupport = true;
  };
  hermes = inputs.numtide-llm-agents.packages.${system}.hermes-agent;
  hermesOfficialPlugins = pkgs.fetchFromGitHub {
    owner = "NousResearch";
    repo = "hermes-official-plugins";
    rev = "2fadff8773c28cc499e3688fe43e54bec8bbfc87";
    hash = "sha256-NGdtFNaP1bw0pr+FbkDORgLGBfM/FXHvmuQ1cLNmyxk=";
  };
in
{
  customGit = {
    userName = "Jakob Stender Guldberg";
    userEmail = "jakob1379@gmail.com";
  };

  customPackages = {
    gui.enable = lib.mkForce true;
    core.packages = lib.mkForce (builtins.filter (p: p != pkgs.btop) packageSets.core);
  };

  home.packages = lib.mkAfter (
    with pkgs;
    [
      clockify
      slack
      adw-gtk3
      cachix
      glab
      hermes
      solidcraft
      btopRocm
      # teams-for-linux
      kdePackages.qt6ct
      libsForQt5.qt5ct
      nwg-look
    ]
  );

  services.restic = {
    enable = true;
    backups =
      let
        home = config.home.homeDirectory;
        repo = {
          repository = "rclone:gdrive-private:backups/amd";
          passwordCommand = "${lib.getExe pkgs.python3Packages.keyring} get restic gdrive-private";
          extraOptions = [ "rclone.program=${lib.getExe pkgs.rclone}" ];
          rcloneOptions.drive-use-trash = false;
        };
      in
      {
        gdrive-private = repo // {
          initialize = true;
          paths = [ home ];

          backupPrepareCommand = "timeout 5m ${repo.passwordCommand} >/dev/null";

          extraBackupArgs = [
            "--one-file-system"
            "--exclude-caches"
            "--retry-lock=30m"
          ];

          exclude = [
            "${home}/dropbox-private"
            "${home}/gdrive-private"
            "${home}/gphotos-private"
            "${home}/mega-private"
            "${home}/onedrive-*"

            "${home}/.agent-browser/browsers"
            "${home}/.android*/avd"
            "${home}/.android*/cache"
            "${home}/.bun/install/cache"
            "${home}/.cargo/git"
            "${home}/.cargo/registry"
            "${home}/.config/**/Cache"
            "${home}/.config/**/CacheStorage"
            "${home}/.config/**/CachedData"
            "${home}/.config/**/Code Cache"
            "${home}/.config/**/GPUCache"
            "${home}/.config/**/component_crx_cache"
            "${home}/.docker/buildx"
            "${home}/.gradle/caches"
            "${home}/.gradle/wrapper"
            "${home}/.local/share/NuGet/http-cache"
            "${home}/.local/share/Steam"
            "${home}/.local/share/Trash"
            "${home}/.local/share/baloo"
            "${home}/.local/share/containers/storage/overlay*"
            "${home}/.local/share/pnpm/store"
            "${home}/.local/share/uv"
            "${home}/.npm/_cacache"
            "${home}/.npm/_npx"
            "${home}/.nuget/packages"
            "${home}/.pub-cache"
            "${home}/.rustup/downloads"
            "${home}/.rustup/tmp"
            "${home}/.rustup/toolchains"
            "${home}/.texlive*"
            "${home}/.var/app/*/cache"
            "${home}/go/pkg"

            ".cache"
            ".direnv"
            ".dspy_cache"
            ".terraform"
            ".uv-cache"
            ".venv"
            "__pycache__"
            "lib/python*/site-packages"
            "node_modules"
          ];

          timerConfig = {
            OnCalendar = "hourly";
            RandomizedDelaySec = "5m";
          };
        };

        gdrive-private-maintenance = repo // {
          createWrapper = false;

          backupPrepareCommand = "until ${repo.passwordCommand} >/dev/null; do sleep 600; done";

          pruneOpts = [
            "--retry-lock=2h"
            "--keep-hourly 48"
            "--keep-daily 14"
            "--keep-weekly 8"
            "--keep-monthly 12"
            "--keep-yearly 3"
          ];

          checkOpts = [
            "--retry-lock=2h"
            "--with-cache"
          ];

          timerConfig = {
            OnCalendar = "Sun *-*-* 12:30:00";
            RandomizedDelaySec = "15m";
            Persistent = true;
          };
        };
      };
  };

  systemd.user.services = {
    restic-backups-gdrive-private = {
      Unit.OnFailure = "restic-backup-failed@%N.service";
      Service.SuccessExitStatus = 3;
    };
    restic-backups-gdrive-private-maintenance.Unit.OnFailure = "restic-backup-failed@%N.service";

    "restic-backup-failed@" = {
      Unit.Description = "Notify that %i failed";
      Service = {
        Type = "oneshot";
        ExecStart = "${lib.getExe pkgs.libnotify} --urgency=critical --app-name=restic \"Google Drive backup failed\" \"Is KeePassXC unlocked? Details: journalctl --user -u %i\"";
      };
    };
  };

  # Hermes stages plugins by copy+rename, which fails on read-only store dirs, and rewrites config.yaml itself;
  # so install a writable plugin copy and enforce the Docker sandbox for tool calls instead of owning either file
  home.activation.hermes = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
    plugin="$HOME/.hermes/plugins/claude-subscription-directsdk"
    staged="$HOME/.hermes/.claude-subscription-directsdk.new"
    run ${pkgs.coreutils}/bin/mkdir -p "$HOME/.hermes/plugins"
    run ${pkgs.coreutils}/bin/rm -rf "$staged"
    run ${pkgs.coreutils}/bin/cp -r --no-preserve=mode ${hermesOfficialPlugins}/claude-subscription-directsdk "$staged"
    if [[ -e "$plugin" ]]; then
      run ${pkgs.coreutils}/bin/mv -T --exchange "$staged" "$plugin"
      run ${pkgs.coreutils}/bin/rm -rf "$staged"
    else
      run ${pkgs.coreutils}/bin/mv "$staged" "$plugin"
    fi
    for kv in backend=docker cwd=/workspace docker_mount_cwd_to_workspace=true docker_run_as_host_user=true; do
      run ${hermes}/bin/hermes config set "terminal.''${kv%%=*}" "''${kv#*=}" >/dev/null
    done
  '';
}
