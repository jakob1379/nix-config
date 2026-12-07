# t3code from https://github.com/NixOS/nixpkgs/pull/589125 until it reaches nixos-unstable-small.
src: final: prev:

let
  # the PR predates nixpkgs#587795, which pins T3 Connect to nixpkgs cloudflared
  pr = (final.callPackage "${src}/pkgs/by-name/t3/t3code/package.nix" { }).overrideAttrs (old: {
    buildCommand = old.buildCommand + ''
      for program in "$out"/bin/*; do
        wrapProgram "$program" --set-default T3CODE_CLOUDFLARED_PATH ${final.lib.getExe final.cloudflared}
      done
    '';
  });
in
{
  t3code =
    if final.lib.versionOlder prev.t3code.version pr.version then
      pr
    else
      final.lib.warn "t3code ${prev.t3code.version} landed upstream: drop overlays/t3code-pr589125.nix and the nixpkgs-t3code input" prev.t3code;
}
