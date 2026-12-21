{ inputs, ... }:

{
  imports = [
    inputs.agent-skills.homeManagerModules.default
    inputs.nix-terma.homeManagerModules.default
    inputs.waytorandr.homeManagerModules.default
    ./dotfiles.nix
    ./hm-profile-add.nix
    ./packages.nix
    ./programs.nix
    ./services.nix
    ./terma.nix
  ];
}
