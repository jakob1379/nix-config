# t3code fixes shared by the home configs and the homelab t3code container.
inputs: [
  (import ../overlays/t3code-pr589125.nix inputs.nixpkgs-t3code)
  (import ../overlays/t3code-native-addons.nix)
  (import ../overlays/t3code-preview-browser.nix)
]
