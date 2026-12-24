{ pkgs, home }:
let
  inherit (home) config;
  inherit (pkgs) lib;
  templates = "${config.programs.noctalia.package}/share/noctalia/assets/templates";
  enabled = config.programs.noctalia.settings.theme.templates.builtin_ids or [ ];
  gtkVersions = lib.filter (version: lib.elem "gtk${version}" enabled) [
    "3"
    "4"
  ];
  yaziHook = pkgs.fetchurl {
    url = "https://raw.githubusercontent.com/noctalia-dev/community-templates/e970db1e591d8ca730630600f3f413ee31a71613/yazi/apply.sh";
    hash = "sha256-obFl2gWA4V+GuOj5KLf3FmU/o80bR4WKPJpN/ywGQP8=";
  };
in
pkgs.runCommand "noctalia-hooks-test" { nativeBuildInputs = [ pkgs.niri ]; } ''
  export HOME=$PWD XDG_CONFIG_HOME=$PWD/config
  mkdir -p config/niri config/yazi
  ln -s ${config.home.file.".config/niri/config.kdl".source} config/niri/config.kdl
  ln -s ${config.xdg.configFile."yazi/theme.toml".source} config/yazi/theme.toml
  ${lib.concatMapStrings (version: ''
    install -D /dev/null config/gtk-${version}.0/noctalia.css
  '') gtkVersions}

  status=0
  niri validate -c config/niri/config.kdl || { echo "FAIL: niri without noctalia.kdl"; status=1; }
  sed '/^layout {/q' config/niri/config.kdl | grep '^include .*noctalia.kdl' || { echo "FAIL: noctalia.kdl must come before layout"; status=1; }
  bash ${templates}/niri/apply.sh apply || { echo "FAIL: niri hook"; status=1; }
  bash ${templates}/gtk/apply.sh light || { echo "FAIL: gtk hook"; status=1; }
  bash ${yaziHook} || { echo "FAIL: yazi hook"; status=1; }
  [ "$status" = 0 ]
  touch $out
''
