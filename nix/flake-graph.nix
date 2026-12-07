{
  pkgs,
  self,
  inputs,
}:
pkgs.runCommand "flake-graph.svg"
  {
    nativeBuildInputs = [ pkgs.python3 ];
    passAsFile = [ "data" ];
    data = builtins.toJSON {
      inputs = builtins.attrNames (removeAttrs inputs [ "self" ]);
      featured = [
        "nixpkgs"
        "home-manager"
        "nix-index-database"
        "git-hooks"
        "zen-browser"
        "vicinae-extensions"
        "superpowers-src"
      ];
      nixos = builtins.attrNames self.nixosConfigurations;
      home = builtins.attrNames self.homeConfigurations;
    };
  }
  ''
    python3 ${./flake-graph.py} < "$dataPath" > $out
  ''
