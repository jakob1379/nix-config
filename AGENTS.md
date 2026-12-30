# nix-config

`dotfiles/AGENTS.md` is not about this repo. Home Manager installs it as the
global instructions for coding agents, so put notes about this repo here.

## Checks

CI does not run the git hooks. Build them before you push. Unlike `nix fmt`,
this does not change your files:

```bash
nix build --no-link -L .#checks.x86_64-linux.pre-commit-check
```

To build one package of a home without the rest of it, filter the list it is in.
`config.programs.vicinae.extensions` works the same way:

```bash
nix build --impure --no-link -L --expr 'builtins.filter (p: p.name or "" == "nix-find")
  (builtins.getFlake (toString ./.)).homeConfigurations."jsg@amd".config.home.packages'
```

To run a check from `tests/` against a changed home, put this in a scratch file
and build it with `nix build --impure --no-link -L -f <file>`:

```nix
let
  flake = builtins.getFlake "git+file:///path/to/nix-config";
  pkgs = flake.inputs.nixpkgs.legacyPackages.x86_64-linux;
in
import "${flake}/tests/noctalia-hooks.nix" {
  inherit pkgs;
  home = flake.homeConfigurations."jsg@amd".extendModules {
    modules = [ { programs.noctalia.settings.theme.mode = pkgs.lib.mkForce "dark"; } ];
  };
}
```
