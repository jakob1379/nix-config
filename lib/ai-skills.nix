{ inputs, lib }:
let
  # prototype is left out: mattpocock-skills ships a skill with the same name.
  emilSkills = lib.mapAttrs (name: _: "${inputs.emil-skill-src}/skills/${name}") (
    lib.filterAttrs (name: type: type == "directory" && name != "prototype") (
      builtins.readDir "${inputs.emil-skill-src}/skills"
    )
  );
  tstackSkills = lib.mapAttrs (name: _: "${inputs.tstack-src}/skills/${name}") (
    lib.filterAttrs (_: type: type == "directory") (builtins.readDir "${inputs.tstack-src}/skills")
  );
in
emilSkills
// tstackSkills
// {
  aggregate-code-quality-report = ../dotfiles/skills/aggregate-code-quality-report;
  asd-ste100 = "${inputs.asd-ste100-skill-src}";
  converge-review = "${inputs.converge-review-src}/skills/converge-review";
  frontend-design = "${inputs.claude-plugins-src}/plugins/frontend-design/skills/frontend-design";
  progress-party = ../dotfiles/skills/progress-party;
  redesign = ../dotfiles/skills/redesign;
  unslop = "${inputs.cursor-plugins-src}/pstack/skills/unslop";
}
