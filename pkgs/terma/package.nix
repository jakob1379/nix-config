{
  lib,
  stdenvNoCC,
  fetchurl,
  terma-tap-src,
}:
let
  cask = builtins.readFile "${terma-tap-src}/Casks/terma.rb";
  field = regex: lib.head (builtins.match ".*${regex}.*" cask);
  asset =
    {
      x86_64-linux = "terma_Linux_x86_64.tar.gz";
      aarch64-linux = "terma_Linux_arm64.tar.gz";
    }
    .${stdenvNoCC.hostPlatform.system};
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "terma";
  version = field ''version "([^"]+)"'';
  src = fetchurl {
    url = "https://github.com/miradorlabs/terma-cli/releases/download/v${finalAttrs.version}/${asset}";
    sha256 = field ''sha256 "([0-9a-f]+)"[[:space:]]+url "[^"]*/${asset}"'';
  };
  sourceRoot = ".";
  installPhase = ''
    runHook preInstall
    install -Dm755 terma $out/bin/terma
    $out/bin/terma setup --managed-config $TMPDIR/managed --managed-terma $out/bin/terma
    plugin=$out/share/claude-code/plugins/terma
    install -Dm444 $TMPDIR/managed/claude-managed-settings.json $plugin/hooks/hooks.json
    mkdir -p $plugin/.claude-plugin
    echo '{"name":"terma","version":"${finalAttrs.version}"}' > $plugin/.claude-plugin/plugin.json
    runHook postInstall
  '';
})
