# https://github.com/nix-community/home-manager/pull/10320
{ lib, options, ... }:

let
  upstream =
    (lib.findFirst
      (def: lib.hasSuffix "/modules/home-environment.nix" def.file && def.value ? installPackages)
      (throw "home-environment.nix no longer defines installPackages")
      options.home.activation.definitionsWithLocations
    ).value.installPackages;
  broken = "profile install";
in
{
  home.activation.installPackages =
    if lib.hasInfix broken upstream.data then
      lib.mkForce (
        upstream
        // {
          data =
            builtins.replaceStrings
              [ broken ]
              [
                "profile $(nix profile add --help &> /dev/null && echo add || echo install)"
              ]
              upstream.data;
        }
      )
    else
      lib.warn "home-manager uses nix profile add upstream: drop home/modules/hm-profile-add.nix" (
        lib.mkIf false null
      );
}
