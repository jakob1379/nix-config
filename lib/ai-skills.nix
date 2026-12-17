{
  inputs,
  lib,
  pkgs,
}:
let
  # prototype is left out: mattpocock-skills ships a skill with the same name.
  emilSkills = lib.mapAttrs (name: _: "${inputs.emil-skill-src}/skills/${name}") (
    lib.filterAttrs (name: type: type == "directory" && name != "prototype") (
      builtins.readDir "${inputs.emil-skill-src}/skills"
    )
  );
in
emilSkills
// {
  aggregate-code-quality-report = ../dotfiles/skills/aggregate-code-quality-report;
  asd-ste100 = "${inputs.asd-ste100-skill-src}";
  converge-review = "${inputs.converge-review-src}/skills/converge-review";
  frontend-design = "${inputs.claude-plugins-src}/plugins/frontend-design/skills/frontend-design";
  # Manual-only: attribution notes on comments only when explicitly asked for.
  leaving-pr-comments =
    pkgs.runCommand "leaving-pr-comments" { src = "${inputs.tstack-src}/skills/leaving-pr-comments"; }
      ''
        cp -r $src $out
        chmod -R u+w $out
        sed -i '/^description:/a disable-model-invocation: true' $out/SKILL.md
        printf 'policy:\n  allow_implicit_invocation: false\n' >> $out/agents/openai.yaml
        grep -q '^disable-model-invocation: true$' $out/SKILL.md
      '';
  progress-party = ../dotfiles/skills/progress-party;
  redesign = ../dotfiles/skills/redesign;
  unslop = "${inputs.cursor-plugins-src}/pstack/skills/unslop";
}
