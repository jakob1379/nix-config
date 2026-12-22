{
  config,
  modulesPath,
  pkgs,
  ...
}:
{
  imports = [
    (modulesPath + "/profiles/qemu-guest.nix")
    ./t3code.nix
  ];

  networking.hostName = "homelab";
  networking.networkmanager.enable = true;
  networking.firewall = {
    enable = true;
    trustedInterfaces = [ "docker0" ]; # default Docker bridge
    allowedTCPPorts = [ 8123 ]; # HA port (host-facing)
  };

  time.timeZone = "Europe/Copenhagen";

  # amdgpu firmware for the Radeon 680M passed through from Proxmox (VAAPI for Jellyfin).
  hardware.enableRedistributableFirmware = true;

  services.qemuGuest.enable = true;
  services.resolved.enable = true;
  services.netbird.enable = true;

  systemd.services.${config.services.netbird.clients.default.service.name}.path = [
    pkgs.shadow
    pkgs.util-linux
  ];

  boot.loader.grub.enable = true;
  boot.loader.grub.devices = [ "nodev" ];
  boot.growPartition = true;
  boot.kernel.sysctl = {
    "net.ipv4.conf.all.arp_ignore" = 1;
    "net.ipv4.conf.all.arp_announce" = 2;
  };

  nix = {
    gc = {
      automatic = true;
      dates = "daily";
      options = "--delete-older-than 7d";
    };
    settings = {
      experimental-features = [
        "nix-command"
        "flakes"
      ];
      trusted-users = [
        "root"
        "jsg"
        "deploy"
      ];
      auto-optimise-store = true;
    };
  };

  system.autoUpgrade = {
    enable = true;
    dates = "03:00";
    randomizedDelaySec = "30min";
    fixedRandomDelay = true;
    persistent = true;

    flake = "github:jakob1379/nix-config#vm-docker-main";
    flags = [ "-L" ];
    operation = "boot";
    upgrade = false;

    allowReboot = true;
    rebootWindow = {
      lower = "01:00";
      upper = "05:00";
    };

    runGarbageCollection = true;
  };

  security.sudo.wheelNeedsPassword = false;

  environment.systemPackages = with pkgs; [
    git
    nano
    curl
    bat
  ];

  fileSystems."/" = {
    device = "/dev/disk/by-label/nixos";
    autoResize = true;
    fsType = "ext4";
  };

  users.users.jsg = {
    isNormalUser = true;
    description = "Jakob Stender Guldberg";
    extraGroups = [
      "networkmanager"
      "wheel"
      "docker"
    ];
    initialHashedPassword = "$y$j9T$VJd3I/BqxcnLrCv0HnRx1.$IhfmwBjIiqWz0seqIJ19ujfowZRV6718lzsFZ4cdrp5";
  };

  systemd.services.expire-initial-jsg-password = {
    description = "Expire the initial jsg password on first boot";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-user-sessions.service" ];
    unitConfig.ConditionFirstBoot = true;
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${pkgs.shadow}/bin/cha" + "ge -d 0 jsg";
    };
  };

  virtualisation.docker.enable = true;

  security.sudo.package = pkgs.sudo.override { withInsults = true; };

  system.stateVersion = "25.05";
}
