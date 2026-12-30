{
  description = "Home Manager configuration of jga";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
    nixpkgs-small.url = "github:nixos/nixpkgs/nixos-unstable-small";
    flake-utils.url = "github:numtide/flake-utils";
    git-hooks = {
      url = "github:cachix/git-hooks.nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    nix-index-database = {
      url = "github:nix-community/nix-index-database";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    nix-terma = {
      url = "github:miradorlabs/nix-terma";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.nixpkgs-x86_64-darwin.follows = "nixpkgs";
    };
    agent-skills = {
      url = "github:Kyure-A/agent-skills-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    ai-usagebar = {
      url = "github:akitaonrails/ai-usagebar";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    waytorandr = {
      url = "github:jakob1379/waytorandr";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    flyline = {
      url = "github:HalFrgrd/flyline";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # no nixpkgs follows: keeps store paths identical to cache.numtide.com
    numtide-llm-agents.url = "github:numtide/llm-agents.nix";
    navi-cheats-src = {
      url = "github:denisidoro/cheats";
      flake = false;
    };
    navi-tldr-pages-src = {
      url = "github:denisidoro/navi-tldr-pages";
      flake = false;
    };
    asd-ste100-skill-src = {
      url = "github:danyuchn/asd-ste100-skill";
      flake = false;
    };
    claude-plugins-src = {
      url = "github:anthropics/claude-plugins-official";
      flake = false;
    };
    converge-review-src = {
      url = "github:jakob1379/converge-review";
      flake = false;
    };
    cursor-plugins-src = {
      url = "github:cursor/plugins";
      flake = false;
    };
    emil-skill-src = {
      url = "github:emilkowalski/skill";
      flake = false;
    };
    mattpocock-skills-src = {
      url = "github:mattpocock/skills";
      flake = false;
    };
    open-code-review-src = {
      url = "github:alibaba/open-code-review";
      flake = false;
    };
    ponytail-src = {
      url = "github:DietrichGebert/ponytail";
      flake = false;
    };
    superpowers-src = {
      url = "github:obra/superpowers";
      flake = false;
    };
    tstack-src = {
      url = "github:t3dotgg/tstack";
      flake = false;
    };
    vicinae-extensions = {
      url = "github:vicinaehq/extensions";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    zen-browser = {
      url = "github:youwen5/zen-browser-flake";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    inputs@{
      self,
      git-hooks,
      nixpkgs,
      ...
    }:
    let
      lib = import ./lib { inherit nixpkgs inputs; };
      inherit (lib) forAllSystems generalPackages;
    in
    {
      homeConfigurations = import ./home { inherit lib; };
      nixosConfigurations = import ./nixos { inherit nixpkgs inputs lib; };
      checks = forAllSystems (
        pkgs:
        {
          inherit (self.packages.${pkgs.stdenv.hostPlatform.system}) agent-skills;
          flake-graph = pkgs.runCommand "flake-graph-check" { } ''
            if ! diff -u ${./.github/assets/flake-graph.svg} ${
              self.packages.${pkgs.stdenv.hostPlatform.system}.flake-graph
            }; then
              echo "flake-graph.svg is stale; run: nix build .#flake-graph && install -m644 result .github/assets/flake-graph.svg" >&2
              exit 1
            fi
            touch $out
          '';
          pre-commit-check = git-hooks.lib.${pkgs.stdenv.hostPlatform.system}.run (
            import ./nix/git-hooks.nix {
              inherit pkgs;
              inherit (nixpkgs) lib;
            }
          );
          nix-find =
            pkgs.runCommand "nix-find-test"
              {
                nativeBuildInputs = [
                  pkgs.git
                  pkgs.jq
                  pkgs.nix
                  pkgs.procps
                ];
              }
              ''
                bash ${./tests/nix-find.sh} ${./bin/nix-find}
                touch $out
              '';
          docker-volume-copy = pkgs.runCommand "docker-volume-copy-test" { } ''
            bash ${./tests/docker-volume-copy.sh} ${./bin/docker-volume-copy}
            touch $out
          '';
        }
        // nixpkgs.lib.optionalAttrs (pkgs.stdenv.hostPlatform.system == "x86_64-linux") {
          noctalia-widgets = import ./tests/noctalia-widgets.nix {
            inherit pkgs;
            home = self.homeConfigurations."jsg@amd";
          };
          vm-install = import ./tests/install.nix {
            inherit pkgs;
            home = self.homeConfigurations."jsg@amd";
            installScript = ./install.sh;
          };
          server = import ./tests/server.nix {
            inherit pkgs;
            serverModule = ./nixos/hosts/vm/base.nix;
          };
          noctalia-hooks = import ./tests/noctalia-hooks.nix {
            inherit pkgs;
            home = self.homeConfigurations."jsg@amd";
          };
          restic-home-excludes = import ./tests/restic-home-excludes.nix {
            inherit pkgs;
            home = self.homeConfigurations."jsg@amd";
          };
        }
      );
      packages = forAllSystems (
        pkgs:
        {
          flake-graph = import ./nix/flake-graph.nix { inherit pkgs self inputs; };
          agent-skills = pkgs.runCommand "agent-skills" { } (
            nixpkgs.lib.concatStrings (
              nixpkgs.lib.mapAttrsToList
                (name: src: ''
                  mkdir -p $out
                  cp -rL ${src} $out/${name}
                  test -f $out/${name}/SKILL.md
                '')
                (
                  import ./lib/ai-skills.nix {
                    inherit inputs;
                    inherit (nixpkgs) lib;
                  }
                )
            )
          );
        }
        // nixpkgs.lib.optionalAttrs (pkgs.stdenv.hostPlatform.system == "x86_64-linux") {
          portable-shell = import ./nix/portable-shell.nix {
            hm = self.homeConfigurations."jsg@amd";
          };
        }
      );
      formatter = forAllSystems (
        pkgs:
        let
          inherit (self.checks.${pkgs.stdenv.hostPlatform.system}.pre-commit-check) config;
          inherit (config) configFile package;
        in
        pkgs.writeShellScriptBin "prek-fmt" ''
          ${pkgs.lib.getExe package} run --all-files --config ${configFile}
        ''
      );
      devShells = forAllSystems (pkgs: {
        default =
          let
            inherit (self.checks.${pkgs.stdenv.hostPlatform.system}) pre-commit-check;
            inherit (pre-commit-check.config) configFile installStages package;
            git = pkgs.lib.getExe pkgs.git;
            prek = pkgs.lib.getExe package;
            hookStages = pkgs.lib.concatStringsSep " " (pkgs.lib.remove "manual" installStages);
          in
          pkgs.mkShell {
            packages = (generalPackages pkgs) ++ pre-commit-check.enabledPackages;
            shellHook = ''
              ${pre-commit-check.shellHook}
              common_dir=$(${git} rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
              if [ -n "$common_dir" ] && {
                [ "$(${git} config --local core.hooksPath)" != "$common_dir/hooks" ] \
                  || ! grep -qF -- '--config="${configFile}"' "$common_dir/hooks/pre-commit" 2>/dev/null
              }; then
                ${git} config --local --unset-all core.hooksPath || true
                for stage in ${hookStages}; do
                  ${prek} install -f -c ${configFile} -t "$stage"
                done
                ${git} config --local core.hooksPath "$common_dir/hooks"
              fi
              export SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt
              export PS1="(dotfiles-shell 🫥) $PS1"
            '';
          };
      });
    };
}
