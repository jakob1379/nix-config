{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.terma;
  relayToken = "${config.xdg.stateHome}/terma/relay/token";
  mcpHeadersHelper = pkgs.writeShellScript "terma-mcp-headers" ''
    env -u TERMA_PROFILE ${lib.getExe' cfg.package "terma"} auth token --json \
      | ${lib.getExe pkgs.jq} -ce --arg team ${lib.escapeShellArg (toString cfg.mcpTeam)} \
        '{Authorization: ("Bearer " + (.access_token // error("terma: not signed in as a user"))), "X-Terma-Team": (if $team == "" then .project_id else $team end)}'
  '';
in
{
  options.programs.terma = {
    profile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "terma profile that records sessions; null uses the active one. The MCP always reads as the active profile's user sign-in.";
    };
    mcpTeam = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Terma project id the MCP reads; null uses the project chosen at sign-in.";
    };
    statusLineRenderer = lib.mkOption {
      type = lib.types.str;
      default = "bash ~/.claude/statusline-command.sh";
      description = "Claude Code status line command that terma wraps to capture plan usage.";
    };
  };

  config = lib.mkIf cfg.enable {
    programs.terma.agents.claude.enable = lib.mkDefault config.programs.claude-code.enable;
    programs.claude-code = lib.mkIf cfg.agents.claude.enable {
      mcpServers.terma = {
        type = "http";
        url = "https://mcp.terma.ai/mcp";
        headersHelper = "${mcpHeadersHelper}";
      };
      settings = {
        statusLine.command = lib.mkForce "command -v terma >/dev/null 2>&1 && exec terma hook statusline || exec /bin/sh -c ${lib.escapeShellArg cfg.statusLineRenderer}";
        env.TERMA_PROFILE = lib.mkIf (cfg.profile != null) cfg.profile;
      };
    };
    xdg.configFile."terma/setup/claude-statusline.json" = lib.mkIf cfg.agents.claude.enable {
      text = builtins.toJSON {
        "${config.home.homeDirectory}/.claude/settings.json".previous = {
          type = "command";
          command = cfg.statusLineRenderer;
        };
      };
    };
    systemd.user.services.terma-relay = lib.mkIf cfg.agents.claude.enable {
      Unit.Description = "terma local OTLP relay";
      Service = {
        ExecStart = "${lib.getExe' cfg.package "terma"} relay run --service --idle 0 --quiet";
        Restart = "on-failure";
        RestartSec = 5;
        Environment = lib.optional (cfg.profile != null) "TERMA_PROFILE=${cfg.profile}";
        TimeoutStopSec = 180;
      };
      Install.WantedBy = [ "default.target" ];
    };
    systemd.user.paths.terma-relay = lib.mkIf cfg.agents.claude.enable {
      Unit.Description = "Start the terma relay after sign-in";
      Path.PathChanged = relayToken;
      Install.WantedBy = [ "default.target" ];
    };
  };
}
