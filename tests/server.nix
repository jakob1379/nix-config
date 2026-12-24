{ pkgs, serverModule }:
pkgs.testers.runNixOSTest {
  name = "server";
  nodes.machine = {
    imports = [ serverModule ];
    boot.growPartition = pkgs.lib.mkForce false;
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
    failed = machine.succeed("systemctl list-units --failed --plain --no-legend").strip()
    assert not failed, failed
  '';
}
