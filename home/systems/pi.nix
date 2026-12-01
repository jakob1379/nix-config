{ lib, ... }:
{
  # System-specific overrides for Raspberry Pi
  customPackages.gui.enable = false;
  programs.claude-code.enable = lib.mkForce false;
  programs.terma.enable = lib.mkForce false;
}
