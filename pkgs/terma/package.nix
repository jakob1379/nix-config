{
  stdenvNoCC,
  fetchurl,
}:
let
  assets = {
    x86_64-linux = {
      name = "Linux_x86_64";
      hash = "sha256-7aV8/HEWVUMavIFqV3hvbnFq08QG3A7vSmYQubInsLs=";
    };
    aarch64-linux = {
      name = "Linux_arm64";
      hash = "sha256-AKoxhL2wGddDsObgFHnYnsnVygw1ySwJWb5m5AxTfTc=";
    };
  };
  asset = assets.${stdenvNoCC.hostPlatform.system};
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "terma";
  version = "0.3.2";
  src = fetchurl {
    url = "https://github.com/miradorlabs/terma-cli/releases/download/v${finalAttrs.version}/terma_${asset.name}.tar.gz";
    inherit (asset) hash;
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
