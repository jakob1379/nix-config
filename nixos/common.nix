{
  config,
  pkgs,
  lib,
  ...
}:
{
  imports = [ ./tpm-luks.nix ];

  # Disable screenreader
  services.orca.enable = false;

  # Nix settings
  nix = {
    distributedBuilds = true;
    gc = {
      automatic = true;
      dates = "weekly";
      options = "--delete-older-than 7d";
    };
    settings = {
      auto-optimise-store = true;
      experimental-features = [
        "nix-command"
        "flakes"
      ];
    };
  };

  # Networking
  networking.networkmanager.enable = true;
  services.resolved.enable = true;
  services.upower.enable = true;
  services.power-profiles-daemon.enable = true;

  # Timezone
  time.timeZone = "Europe/Copenhagen";

  # Locale support (hosts may override defaultLocale)
  i18n.supportedLocales = [
    "en_US.UTF-8/UTF-8"
    "en_DK.UTF-8/UTF-8"
    "da_DK.UTF-8/UTF-8"
  ];
  i18n.extraLocaleSettings =
    let
      defaultLocale = "en_US.UTF-8";
    in
    {
      LC_ADDRESS = defaultLocale;
      LC_IDENTIFICATION = defaultLocale;
      LC_MEASUREMENT = defaultLocale;
      LC_MONETARY = defaultLocale;
      LC_NAME = defaultLocale;
      LC_NUMERIC = defaultLocale;
      LC_PAPER = defaultLocale;
      LC_TELEPHONE = defaultLocale;
      LC_TIME = "en_DK.UTF-8";
    };

  # X / Plasma defaults
  services.xserver.enable = true;
  services.displayManager = {
    sddm.enable = true;
    sddm.wayland.enable = true;
    sddm.theme = "breeze";
    defaultSession = "niri";
  };

  qt.enable = true;
  services.desktopManager.plasma6 = {
    enable = true;
    enableQt5Integration = true;
  };
  environment.plasma6.excludePackages = with pkgs.kdePackages; [ kate ];

  # Common services
  services.fwupd.enable = true;
  services.udisks2.enable = true;

  services.netbird = {
    ui.enable = true;
    enable = true;
  };

  # Hardware defaults
  hardware.sensor.iio.enable = true;
  hardware.graphics.enable = true;

  # Virtualisation
  virtualisation.podman = {
    enable = true;
    extraPackages = [ pkgs.podman-compose ];
  };

  virtualisation.docker.enable = true;
  virtualisation.libvirtd.enable = true;
  programs.dconf.enable = true; # virt-manager/other tools
  programs.gnome-disks.enable = true;

  services.avahi = {
    enable = true;
    nssmdns4 = true;
    openFirewall = true;
  };

  services.printing = {
    enable = true;
    drivers = with pkgs; [
      gutenprint
      hplip
    ];
  };

  # Audio
  services.pulseaudio = {
    enable = false;
    package = pkgs.pulseaudioFull;
  };

  services.pipewire = {
    enable = true;
    alsa.enable = true;
    alsa.support32Bit = true;
    pulse.enable = true;
  };

  security.rtkit.enable = true;
  security.polkit.enable = true;

  services.libinput.enable = true;

  # Convenience utilities
  programs.nix-ld.enable = true;
  programs.nix-ld.libraries = with pkgs; [ ];

  # Allow non-free packages
  nixpkgs.config.allowUnfree = true;

  # Desktop environment helper
  environment.etc."environment.d/desktop-environment.conf".text = ''
    [Environment]
    DESKTOP_SESSION=$XDG_SESSION_DESKTOP
  '';

  security.sudo.package = pkgs.sudo.override { withInsults = true; };

  zramSwap = {
    enable = true;
    memoryPercent = 50;
  };
  boot.kernel.sysctl = {
    "vm.swappiness" = 180;
    "vm.page-cluster" = 0;
  };

  # Some environment vars
  environment.variables.KWIN_DRM_PREFER_COLOR_DEPTH = "24";

  console.keyMap = "dk-latin1";

  # Common system packages
  environment.systemPackages = with pkgs; [
    git
    bat
  ];

  # Common displaylink service and video drivers
  services.xserver.videoDrivers = [
    "modesetting"
  ];

  systemd.services.displaylink = {
    enable = true;
    description = "DisplayLink Manager";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-udevd.service" ];
    requires = [ "systemd-udevd.service" ];
    serviceConfig = {
      Type = "simple";
      ExecStart = "${pkgs.displaylink}/bin/DisplayLinkManager";
      Restart = "on-failure";
      RestartSec = 5;
      User = "root";
      Group = "root";
    };
  };

  # Programs commonly used
  services.iio-niri.enable = true;
  programs.niri = {
    enable = true;
    useNautilus = false;
  };
  xdg.portal = {
    extraPortals = [ pkgs.xdg-desktop-portal-wlr ];
    config.niri."org.freedesktop.impl.portal.Screenshot" = "wlr";
  };
  # wlr 0.9.0 writes every capture to /tmp/out.png; keep it private to the user
  systemd.user.services.xdg-desktop-portal-wlr.serviceConfig = {
    UMask = "0077";
    # an older capture keeps its mode when grim overwrites it
    ExecStartPre = "-${pkgs.coreutils}/bin/chmod 0600 /tmp/out.png";
  };

  services.clamav = {
    daemon.enable = false;
    updater = {
      enable = true;
      interval = "daily";
    };
  };

  systemd.services.clamscan = {
    description = "Weekly ClamAV scan of /home";
    after = [ "clamav-freshclam.service" ];
    wants = [ "clamav-freshclam.service" ];
    serviceConfig = {
      Type = "oneshot";
      Nice = 19;
      IOSchedulingClass = "idle";
      Slice = "system-clamav.slice";
      PrivateTmp = true;
      PrivateDevices = true;
      PrivateNetwork = true;
      ProtectSystem = "strict";
      ProtectHome = "read-only";
      CapabilityBoundingSet = "CAP_DAC_READ_SEARCH";
      NoNewPrivileges = true;
      ProtectKernelTunables = true;
      ProtectControlGroups = true;
      ProtectKernelLogs = true;
      RestrictAddressFamilies = "none";
      SystemCallArchitectures = "native";
      SystemCallFilter = "~@aio";
      PrivateIPC = true;
      PrivatePIDs = true;
      KillSignal = "SIGKILL";
      InaccessiblePaths = [
        "/dev/shm"
        "/dev/mqueue"
      ];
    };
    script = ''
      exec ${config.services.clamav.package}/bin/clamscan ${
        lib.escapeShellArgs (
          [
            "--recursive"
            "--infected"
            "--no-summary"
            "--cross-fs=no"
          ]
          ++ map (re: "--exclude-dir=${re}") [
            "^/home/[^/]+/((dropbox|gdrive|gphotos|mega)-private|onedrive-[^/]*)$"
            "^/home/[^/]+/[.](cache|android|docker|pub-cache|dspy_cache|texlive[^/]*)$"
            "^/home/[^/]+/[.]local/share/(Trash|Steam)$"
            "^/home/[^/]+/[.]var/app/[^/]+/cache$"
            "^/home/[^/]+/[.]gradle/caches$"
            "^/home/[^/]+/[.]npm/_cacache$"
            "^/home/[^/]+/[.]cargo/registry$"
            "^/home/[^/]+/[.]rustup/toolchains$"
            "^/home/[^/]+/go/pkg$"
            "/(node_modules|[.]direnv|[.]venv|__pycache__|[.]mypy_cache|[.]pytest_cache|[.]ruff_cache)$"
          ]
          ++ [ "/home" ]
        )
      }
    '';
  };
  systemd.timers.clamscan = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "weekly";
      Persistent = true;
    };
  };

  # Boot & kernel defaults (shared)
  boot = {
    extraModulePackages = [ config.boot.kernelPackages.evdi ];
    initrd.kernelModules = [ "evdi" ];
    loader.systemd-boot.enable = true;
    loader.efi.canTouchEfiVariables = true;
    kernelPackages = pkgs.linuxPackages_latest;
    kernelModules = [ ];
    kernelParams = [
      "acpi_backlight=native"
      "psmouse.synaptics_intertouch=0"
    ];
  };

  services.gnome.gnome-keyring.enable = false;

  # Firewall default
  networking.firewall = {
    enable = true;
  };

  system.stateVersion = "24.05";
}
