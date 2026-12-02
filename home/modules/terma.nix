{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.terma;
in
{
  options.programs.terma = {
    enable = lib.mkEnableOption "terma";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ../../pkgs/terma/package.nix { };
    };
    enableClaudeCodeIntegration = lib.mkEnableOption "terma hooks in Claude Code" // {
      default = config.programs.claude-code.enable;
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ cfg.package ];
    programs.claude-code.plugins = lib.mkIf cfg.enableClaudeCodeIntegration {
      terma = "${cfg.package}/share/claude-code/plugins/terma";
    };
  };
}
