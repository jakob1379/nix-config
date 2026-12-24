{ pkgs, home }:
let
  inherit (home) config;
  inherit (pkgs) lib;
  inherit (config.programs.noctalia) package settings;
  bar = settings.bar.main;
  names = lib.filter (name: !lib.hasPrefix "group:" name) (
    bar.start ++ bar.center ++ bar.end ++ lib.concatMap (group: group.members) bar.capsule_group
  );
  # `config validate` checks [widget.*] types, not the names a bar lists, so give each bare name a table.
  probe = lib.recursiveUpdate settings {
    plugins.enabled = [ "jakob1379/waytorandr" ];
    widget =
      lib.genAttrs (lib.filter (name: !settings.widget ? ${name}) names) (name: {
        type = name;
      })
      // {
        waytorandr.type = "jakob1379/waytorandr:widget";
      };
  };
in
pkgs.runCommand "noctalia-widgets-test" { } ''
  export HOME=$PWD XDG_CONFIG_HOME=$PWD/config XDG_STATE_HOME=$PWD/state
  export XDG_DATA_HOME=${config.home-files}/.local/share
  install -D ${(pkgs.formats.toml { }).generate "config.toml" probe} config/noctalia/config.toml
  ${lib.getExe package} config validate 2>&1 | tee validate.log
  grep -q 'Config is valid$' validate.log
  touch $out
''
