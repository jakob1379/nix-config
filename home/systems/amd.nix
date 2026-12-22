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
