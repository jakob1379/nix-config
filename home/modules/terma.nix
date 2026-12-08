{
  config,
  inputs,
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
    enable = lib.mkEnableOption "terma";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ../../pkgs/terma/package.nix { inherit (inputs) terma-tap-src; };
    };
    enableClaudeCodeIntegration = lib.mkEnableOption "terma hooks in Claude Code" // {
      default = config.programs.claude-code.enable;
    };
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
    home.packages = [ cfg.package ];
    programs.claude-code = lib.mkIf cfg.enableClaudeCodeIntegration {
      plugins.terma = "${cfg.package}/share/claude-code/plugins/terma";
      mcpServers.terma = {
        type = "http";
        url = "https://mcp.terma.ai/mcp";
        headersHelper = "${mcpHeadersHelper}";
      };
      settings = {
        otelHeadersHelper = "${lib.getExe' cfg.package "terma"} relay auth-header --json || echo '{}'";
        statusLine.command = lib.mkForce "command -v terma >/dev/null 2>&1 && exec terma hook statusline || exec /bin/sh -c ${lib.escapeShellArg cfg.statusLineRenderer}";
        env = {
          TERMA_PROFILE = lib.mkIf (cfg.profile != null) cfg.profile;
          CLAUDE_CODE_ENABLE_TELEMETRY = "1";
          CLAUDE_CODE_ENHANCED_TELEMETRY_BETA = "1";
          OTEL_TRACES_EXPORTER = "otlp";
          OTEL_LOGS_EXPORTER = "otlp";
          OTEL_METRICS_EXPORTER = "otlp";
          OTEL_EXPORTER_OTLP_PROTOCOL = "http/protobuf";
          OTEL_EXPORTER_OTLP_ENDPOINT = "http://127.0.0.1:43180";
          OTEL_LOG_USER_PROMPTS = "1";
          OTEL_LOG_ASSISTANT_RESPONSES = "1";
          OTEL_LOG_TOOL_DETAILS = "1";
          OTEL_LOG_TOOL_CONTENT = "1";
        };
      };
    };
    xdg.configFile."terma/setup/claude-statusline.json" = lib.mkIf cfg.enableClaudeCodeIntegration {
      text = builtins.toJSON {
        "${config.home.homeDirectory}/.claude/settings.json".previous = {
          type = "command";
          command = cfg.statusLineRenderer;
        };
      };
    };
    systemd.user.services.terma-relay = lib.mkIf cfg.enableClaudeCodeIntegration {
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
    systemd.user.paths.terma-relay = lib.mkIf cfg.enableClaudeCodeIntegration {
      Unit.Description = "Start the terma relay after sign-in";
      Path.PathChanged = relayToken;
      Install.WantedBy = [ "default.target" ];
    };
  };
}
