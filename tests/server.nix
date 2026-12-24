{ pkgs, serverModule }:
pkgs.testers.runNixOSTest {
  name = "server";
  nodes.machine = {
    imports = [ serverModule ];
    boot.growPartition = pkgs.lib.mkForce false;
    systemd.services.nixos-upgrade.script = pkgs.lib.mkForce "true";
    virtualisation = {
      memorySize = 2048;
      diskSize = 4096;
    };
  };
  testScript = ''
    machine.wait_for_unit("multi-user.target")
    machine.wait_for_unit("docker.service")
    machine.wait_for_unit("netbird.service")
    machine.wait_for_unit("nixos-upgrade.timer")
    machine.succeed("docker info")
    machine.sleep(10)
    machine.succeed("systemctl is-active netbird.service")
    restarts = machine.succeed("systemctl show -p NRestarts --value netbird.service").strip()
    assert restarts == "0", f"netbird.service restarted {restarts} times"
    failed = machine.succeed("systemctl list-units --failed --plain --no-legend").strip()
    assert not failed, failed
  '';
}
