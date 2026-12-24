{
  pkgs,
  lib,
  config,
  inputs,
  system,
  ...
}:

{
  options.customDotfiles = {
    enableEmacs = lib.mkEnableOption "Emacs dotfiles";
    emacs = lib.mkOption {
      type = lib.types.attrs;
      default = {
        ".emacs.d/config.org".source = ../../dotfiles/emacs/config.org;
        ".emacs.d/early-init.el".source = ../../dotfiles/emacs/early-init.el;
        ".emacs.d/init.el".source = ../../dotfiles/emacs/init.el;
        ".local/share/bash-completion/completions/emacs".source =
          ../../scripts/completions/emacs-completions.sh;
      };
      description = "Emacs dotfiles.";
    };

  };

  config =
    let
      cfg = config.customDotfiles;
    in
    {
      home = {
        file = lib.mkMerge [
          (lib.mkIf cfg.enableEmacs cfg.emacs)
          (lib.mkIf config.customPackages.gui.enable {
            ".local/share/bash-completion/completions/noctalia".source =
              ../../scripts/completions/noctalia-completions.sh;
            ".local/share/noctalia/plugins/waytorandr".source = "${
              inputs.waytorandr.packages.${system}.noctalia-plugin
            }/share/noctalia/plugins/waytorandr";
            ".config/ai-usagebar/config.toml".source = config.lib.file.mkOutOfStoreSymlink (
              config.home.homeDirectory + "/.config/home-manager/dotfiles/ai-usagebar/config.toml"
            );
            ".config/niri/config.kdl".source = ../../dotfiles/niri/config.kdl;
            ".config/vicinae/settings.json".source = config.lib.file.mkOutOfStoreSymlink (
              config.home.homeDirectory + "/.config/home-manager/dotfiles/vicinae/settings.json"
            );
          })
        ];

        sessionPath = [ "$HOME/.local/bin" ];
        sessionVariables = {
          MANPAGER = "env BATMAN_IS_BEING_MANPAGER=yes batman";
          MANROFFOPT = "-c";
          NH_SHOW_ACTIVATION_LOGS = "1";
          NIX_BUILD_CORES = "$(${pkgs.busybox}/bin/nproc --ignore=1)";
          PAGER = "bat -p";
          SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
          T3CODE_TELEMETRY_ENABLED = "false";
        };
      };
      fonts.fontconfig.enable = true;
      systemd.user.sessionVariables.T3CODE_TELEMETRY_ENABLED = "false";
    };
}
