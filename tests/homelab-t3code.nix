# Boots the homelab t3code container module next to Docker and checks that
# port 3773 answers over the NetBird interface (stood in for by a plain
# WireGuard wt0), stays closed on the LAN, and that the container has NAT.
{ pkgs, inputs }:
let
  keys = import "${pkgs.path}/nixos/tests/wireguard/snakeoil-keys.nix";
  wgPort = 51821;
in
pkgs.testers.runNixOSTest {
  name = "homelab-t3code";
  node.specialArgs = { inherit inputs; };

  nodes = {
    homelab =
      { lib, ... }:
      {
        imports = [ ../nixos/hosts/vm/t3code.nix ];

        services.netbird.enable = true;
        virtualisation = {
          docker.enable = true;
          memorySize = 4096;
          cores = 2;
        };

        networking.firewall.allowedUDPPorts = [ wgPort ];
        networking.wireguard.interfaces.wt0 = {
          ips = [ "100.95.0.1/16" ];
          listenPort = wgPort;
          inherit (keys.peer0) privateKey;
          peers = lib.singleton {
            allowedIPs = [ "100.95.0.2/32" ];
            inherit (keys.peer1) publicKey;
          };
        };
      };

    client =
      { lib, pkgs, ... }:
      {
        environment.systemPackages = [ pkgs.curl ];

        networking.wireguard.interfaces.wg0 = {
          ips = [ "100.95.0.2/16" ];
          inherit (keys.peer1) privateKey;
          peers = lib.singleton {
            allowedIPs = [ "100.95.0.1/32" ];
            endpoint = "homelab:${toString wgPort}";
            persistentKeepalive = 5;
            inherit (keys.peer0) publicKey;
          };
        };

        # Something on the "internet" for the container to reach through NAT.
        networking.firewall.allowedTCPPorts = [ 8000 ];
        systemd.services.web = {
          wantedBy = [ "multi-user.target" ];
          serviceConfig.ExecStart = "${lib.getExe pkgs.python3} -m http.server 8000 --directory /etc";
        };
      };
  };

  testScript =
    { nodes, ... }:
    let
      clientLan = nodes.client.networking.primaryIPAddress;
      homelabLan = nodes.homelab.networking.primaryIPAddress;
    in
    ''
      start_all()

      homelab.wait_for_unit("container@t3code.service", timeout=900)
      homelab.wait_until_succeeds(
          "nixos-container run t3code -- systemctl is-active t3code.service", timeout=600
      )
      homelab.wait_until_succeeds(
          "${pkgs.curl}/bin/curl -sf -o /dev/null http://10.233.73.2:3773/", timeout=600
      )

      with subtest("reachable over the NetBird interface"):
          client.wait_for_unit("wireguard-wg0.service")
          client.wait_until_succeeds(
              "curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://100.95.0.1:3773/ | grep -qv '^000$'",
              timeout=300,
          )

      with subtest("closed on the LAN"):
          client.fail("curl -s -o /dev/null --max-time 10 http://${homelabLan}:3773/")

      with subtest("container has outbound NAT"):
          homelab.succeed(
              "nixos-container run t3code -- ${pkgs.curl}/bin/curl -sf --max-time 10 -o /dev/null http://${clientLan}:8000/hostname"
          )

      with subtest("FORWARD rules survive a firewall reload"):
          homelab.succeed("systemctl reload firewall")
          client.succeed(
              "curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://100.95.0.1:3773/ | grep -qv '^000$'"
          )
          client.fail("curl -s -o /dev/null --max-time 10 http://${homelabLan}:3773/")
          homelab.succeed("test $(iptables -S FORWARD | grep -c ve-t3code) -eq 4")
    '';
}
