# T3 Code server in a NixOS container, reachable only over NetBird.
#
# The container gets its own network namespace; nspawn forwards host port
# 3773 to it, and the FORWARD rules below drop that traffic unless it arrives
# on the NetBird interface. First-time setup on the host:
#
#   sudo nixos-container root-login t3code
#   su - t3 -c 'claude auth login'      # authenticate the agent
#   su - t3 -c 't3 pair'                # pairing link for a client
{
  config,
  inputs,
  lib,
  pkgs,
  ...
}:
let
  port = 3773;
  hostAddress = "10.233.73.1";
  localAddress = "10.233.73.2";
  hostIface = "ve-t3code";
  inherit (config.services.netbird.clients.default) interface;

  # Evaluated with the host's nixpkgs config, so the unfree claude-code is allowed.
  t3pkgs = pkgs.appendOverlays (import ../../../lib/t3code-overlays.nix inputs);
  t3code = t3pkgs.t3code.override {
    enableCodex = false;
    enableClaude = true;
  };

  # In match order; inserted in reverse so they land at the top of FORWARD in this
  # order, ahead of Docker's own chains.
  forwardRules = [
    "-i ${hostIface} -j ACCEPT"
    "-o ${hostIface} -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"
    "-i ${interface} -o ${hostIface} -p tcp --dport ${toString port} -j ACCEPT"
    "-o ${hostIface} -j DROP"
  ];
in
{
  assertions = [
    {
      assertion = config.networking.firewall.backend == "iptables";
      message = "nixos/hosts/vm/t3code.nix writes iptables FORWARD rules; port them to the ${config.networking.firewall.backend} backend.";
    }
  ];

  containers.t3code = {
    autoStart = true;
    privateNetwork = true;
    inherit hostAddress localAddress;
    forwardPorts = [
      {
        hostPort = port;
        containerPort = port;
      }
    ];

    config = {
      system.stateVersion = "26.11";

      networking.firewall.allowedTCPPorts = [ port ];
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      users.users.t3 = {
        isNormalUser = true;
        description = "T3 Code server";
      };

      environment.systemPackages = [
        t3code
        t3pkgs.claude-code
        t3pkgs.git
      ];

      systemd.services.t3code = {
        description = "T3 Code server";
        wantedBy = [ "multi-user.target" ];
        wants = [ "network-online.target" ];
        after = [ "network-online.target" ];
        path = [ t3pkgs.git ];
        environment = {
          T3CODE_HOST = "0.0.0.0";
          T3CODE_PORT = toString port;
        };
        serviceConfig = {
          ExecStart = "${lib.getExe' t3code "t3"} serve";
          User = "t3";
          WorkingDirectory = "~";
          Restart = "on-failure";
        };
      };
    };
  };

  networking = {
    # Outbound internet for the agents; NetworkManager must leave the veth alone.
    nat = {
      enable = true;
      internalInterfaces = [ hostIface ];
    };
    networkmanager.unmanaged = [ "interface-name:${hostIface}" ];

    # nspawn DNATs the port on every host address; only NetBird may reach it.
    # extraCommands also runs on firewall reload, so delete before inserting.
    firewall.extraCommands = lib.concatMapStrings (rule: ''
      iptables -w -D FORWARD ${rule} 2>/dev/null || true
      iptables -w -I FORWARD ${rule}
    '') (lib.reverseList forwardRules);
    firewall.extraStopCommands = lib.concatMapStrings (rule: ''
      iptables -w -D FORWARD ${rule} 2>/dev/null || true
    '') forwardRules;
  };
}
