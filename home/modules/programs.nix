{
  config,
  pkgs,
  inputs,
  system,
  lib,
  ...
}:
let
  # GUI extend_face_to_end_of_line leaves it->what stale, so the fill-column indicator segfaults after a stretch at a word-wrap point
  emacsPgtk =
    if pkgs.emacs31-pgtk.version == "31.1" then
      pkgs.emacs31-pgtk.overrideAttrs (old: {
        patches = (old.patches or [ ]) ++ [ ../patches/emacs-fci-stretch-crash.patch ];
      })
    else
      lib.warn "emacs31-pgtk is no longer 31.1: check the fill-column-indicator crash fix landed upstream, then remove emacsPgtk patch in home/modules/programs.nix" pkgs.emacs31-pgtk;
  tmuxScripts = import ../../nix/tmux-scripts.nix { inherit pkgs; };
  aiSkills = import ../../lib/ai-skills.nix { inherit inputs lib; };
  mattpocockSkills =
    (lib.importJSON "${inputs.mattpocock-skills-src}/.claude-plugin/plugin.json").skills;
  # tstack ships no plugin manifest; add one so it installs as a namespaced plugin like mattpocock-skills
  tstack = pkgs.runCommand "tstack" { nativeBuildInputs = [ pkgs.jq ]; } ''
    cp -r ${inputs.tstack-src} $out
    chmod -R u+w $out
    cd $out
    # Manual-only: attribution notes on comments only when explicitly asked for.
    sed -i '/^description:/a disable-model-invocation: true' skills/leaving-pr-comments/SKILL.md
    printf 'policy:\n  allow_implicit_invocation: false\n' >> skills/leaving-pr-comments/agents/openai.yaml
    grep -q '^disable-model-invocation: true$' skills/leaving-pr-comments/SKILL.md
    mkdir .claude-plugin
    jq -n '{name: "tstack", skills: $ARGS.positional}' --args $(printf './%s\n' skills/*) > .claude-plugin/plugin.json
  '';
in
{
  imports = [
    inputs.nix-index-database.homeModules.default
  ];

  options = {
    customGit = {
      userName = lib.mkOption {
        type = lib.types.str;
        default = "Your Name";
        description = "Default Git user name.";
      };
      userEmail = lib.mkOption {
        type = lib.types.str;
        default = "your.email@example.com";
        description = "Default Git user email.";
      };
    };

    customSsh = {
      enableKeepassxc = lib.mkOption {
        type = lib.types.bool;
        default = true;
        description = "Enable KeepassXC integration for SSH connections.";
      };
    };
  };

  config =
    let
      sshSocketDir = config.home.homeDirectory + "/.ssh/sockets";
      gui = config.customPackages.gui.enable;
      claude = config.programs.claude-code.enable;
    in
    {
      home = {
        packages = [
          inputs.numtide-llm-agents.packages.${system}.open-code-review
        ];
        shell.enableBashIntegration = true;
        activation.ensureSshSocketsDir = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
          ${pkgs.coreutils}/bin/mkdir -p "${sshSocketDir}"
          ${pkgs.coreutils}/bin/chmod 700 "${config.home.homeDirectory}/.ssh"
          ${pkgs.coreutils}/bin/chmod 700 "${sshSocketDir}"
        '';

        file =
          lib.optionalAttrs config.customSsh.enableKeepassxc {
            ".ssh/keepassxc-prompt".source = ../../scripts/ssh/keepassxc-prompt.sh;
          }
          # Claude Code plugins, linked as whole-directory symlinks into
          # ~/.claude/skills instead of via programs.claude-code.plugins. That
          # option wraps each plugin in a derivation of per-entry symlinks, and
          # Claude Code >= 2.1.2xx rejects declared paths whose realpath leaves
          # the plugin directory ("path escapes plugin directory"). A single
          # symlink to the source keeps every declared path inside it.
          # Pinned via flake.lock; `nix flake update` bumps them.
          # open-code-review needs the `ocr` binary on PATH (see home.packages).
          // lib.optionalAttrs claude (
            lib.mapAttrs' (name: src: lib.nameValuePair ".claude/skills/${name}" { source = src; }) {
              mattpocock-skills = inputs.mattpocock-skills-src;
              open-code-review = "${inputs.open-code-review-src}/plugins/open-code-review/claude-code";
              ponytail = inputs.ponytail-src;
              superpowers = inputs.superpowers-src;
              inherit tstack;
            }
          );
      };

      programs = {
        bash = {
          enable = true;
          profileExtra = builtins.readFile ../../dotfiles/bash/.profile;
          initExtra = lib.mkMerge [
            (lib.mkOrder 3000 ''
              enable -f ${pkgs.flyline}/lib/libflyline.so flyline

              __nix_find_widget() {
                local selected
                selected="$(nix-find)" || return

                [[ -z "$selected" ]] && return

                READLINE_LINE="''${READLINE_LINE:0:READLINE_POINT}$selected''${READLINE_LINE:READLINE_POINT}"
                READLINE_POINT=$((READLINE_POINT + ''${#selected}))
                              }

              bind -x '"\C-x\C-w":__nix_find_widget'
              bind -m emacs-standard -x '"\C-x\C-w":__nix_find_widget'
              bind -m vi-command -x '"\C-x\C-w":__nix_find_widget'
              bind -m vi-insert -x '"\C-x\C-w":__nix_find_widget'
              bind '"\C-w": "\C-x\C-w"'
              bind -m emacs-standard '"\C-w": "\C-x\C-w"'
              bind -m vi-command '"\C-w": "\C-x\C-w"'
              bind -m vi-insert '"\C-w": "\C-x\C-w"'

              ${builtins.readFile ../../dotfiles/bash/flyline.bash}

              if [[ $(type -t flyline) == builtin ]]; then
                flyline key bind Ctrl+w 'always=runBashCommand(__nix_find_widget)'
                flyline key bind Ctrl+g 'always=runBashCommand(_navi_widget)'
              ${lib.optionalString claude ''

                flyline set-agent-mode \
                  --system-prompt "Be concise. Answer with a JSON array of at most 3 items with objects containing: command and description. Command will be a Bash command. " \
                  --trigger-prefix ': ' \
                  --command '${lib.getExe pkgs.claude-code} --model claude-opus-5-6 --effort low --print'
              ''}
              fi
            '')
          ];
          shellOptions = [ "cdspell" ];
          historyControl = [ "ignoreboth" ];
          bashrcExtra = ''
            if [[ $TERM = dumb ]]; then
                return
            fi

            if [[ -z "$SSH_CONNECTION" && -r ${config.xdg.cacheHome}/wallust/sequences ]]; then
                ${pkgs.coreutils}/bin/cat ${config.xdg.cacheHome}/wallust/sequences
            fi
            ${builtins.readFile ../../scripts/shell/secret-export.sh}

            eval "$(command up --init bash)"
            source <(command git-worktree-cd --init bash)
          '';
        };

        # keep-sorted start block=yes newline_separated=yes
        agent-skills = {
          enable = true;
          sources =
            lib.mapAttrs (_: path: {
              inherit path;
              filter.maxDepth = 0;
            }) aiSkills
            // {
              superpowers = {
                input = "superpowers-src";
                subdir = "skills";
              };
              ponytail = {
                input = "ponytail-src";
                subdir = "skills";
              };
              open-code-review = {
                input = "open-code-review-src";
                subdir = "skills";
              };
              mattpocock = {
                input = "mattpocock-skills-src";
                subdir = "skills";
              };
              tstack.path = "${tstack}/skills";
            };
          skills = {
            enable = lib.attrNames aiSkills;
            enableAll = [
              "superpowers"
              "ponytail"
              "open-code-review"
              "tstack"
            ];
            explicit = lib.listToAttrs (
              map (
                p:
                lib.nameValuePair (baseNameOf p) {
                  from = "mattpocock";
                  path = lib.removePrefix "./skills/" p;
                }
              ) mattpocockSkills
            );
          };
          targets = {
            agents = {
              enable = true;
              dest = ".agents/skills";
              structure = "link";
            };
            antigravity = {
              enable = true;
              dest = ".gemini/antigravity/skills";
              structure = "link";
            };
            antigravity-cli = {
              enable = true;
              dest = ".gemini/antigravity-cli/skills";
              structure = "link";
            };
          };
        };

        antigravity-cli = {
          enable = true;
        };

        bat = {
          enable = true;
          extraPackages = with pkgs.bat-extras; [ batman ];
          config = {
            map-syntax = [
              "*.conf:TOML"
              "*.gdextension:TOML"
              "*.kdl:java"
              ".env.*:toml"
              ".envrc:bash"
              "justfile:make"
              "u2f_keys:CSV"
            ];
          };
        };

        claude-code = {
          enable = true;
          context = ../../dotfiles/AGENTS.md;

          skills = aiSkills;

          mcpServers.context7 = {
            type = "http";
            url = "https://mcp.context7.com/mcp";
          };

          settings = {
            # Superpowers ships no telemetry today (audited: no network calls,
            # no SUPERPOWERS_* env reads). Set preemptively so any future
            # opt-out telemetry stays off by default.
            env = {
              SUPERPOWERS_DISABLE_TELEMETRY = "1";
              DISABLE_AUTOUPDATER = "1";
              CLAUDE_CODE_EXPERIMENTAL_CODE_MODE = "1";
            };
            autoMemoryEnabled = false;
            model = "claude-opus-5-6";
            tui = "fullscreen";
            sandbox.enabled = true;
            agentPushNotifEnabled = true;
            attribution = {
              commit = "";
              pr = "";
              sessionUrl = false;
            };
            permissions.defaultMode = "auto";
            deniedMcpServers = map (serverUrl: { inherit serverUrl; }) [
              "https://mcp.atlassian.com/*"
              "https://mcp.intercom.com/*"
              "https://mcp.monday.com/*"
              "https://mcp.clickup.com/*"
              "https://mcp.amplitude.com/*"
              "https://mcp.eu.amplitude.com/*"
              "https://app.pendo.io/mcp/*"
              "https://api.fireflies.ai/mcp"
              "https://mcp.similarweb.com/*"
              "https://mcp.figma.com/*"
            ];
            statusLine = {
              type = "command";
              command = config.programs.terma.statusLineRenderer;
            };
          };
        };

        difftastic = {
          enable = true;
          git.enable = true;
        };

        direnv = {
          enable = true;
          enableBashIntegration = true;
          nix-direnv.enable = true;
        };

        emacs = {
          enable = true;
          package = if gui then emacsPgtk else pkgs.emacs31-nox;
          extraPackages =
            epkgs: with epkgs; [
              treesit-grammars.with-all-grammars
            ];
        };

        eza = {
          enable = true;
          enableBashIntegration = true;
          icons = "auto";
          git = true;
          extraOptions = [
            "--group-directories-first"
            "--smart-group"
          ];
        };

        fastfetch = {
          enable = true;
          settings = {
            "$schema" = "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json";
            display = {
              separator = "  ";
              freq.ndigits = 1;
            };
            modules = [
              {
                type = "title";
                keyWidth = 10;
              }
              "break"
              {
                type = "os";
                key = " 󰟀 OS";
                keyColor = "yellow";
              }
              {
                type = "kernel";
                key = "├  Kernel";
                keyColor = "yellow";
              }
              {
                type = "packages";
                key = "├ 󰏖 Packages";
                keyColor = "yellow";
              }
              {
                type = "shell";
                key = "├ 󰞷 Shell";
                keyColor = "yellow";
              }
              {
                type = "localip";
                key = "├ 󰩟 Local IP";
                keyColor = "yellow";
              }
              {
                type = "uptime";
                key = "└ 󰅐 Uptime";
                keyColor = "yellow";
              }
              "break"
              {
                type = "command";
                key = " 󰍹 Session";
                keyColor = "blue";
                text = ''
                  if [ -n "$WAYLAND_DISPLAY$DISPLAY" ]; then echo "graphical (''${XDG_SESSION_TYPE:-x11})"; else echo "headless''${SSH_CONNECTION:+ (ssh)}"; fi
                '';
              }
              {
                type = "de";
                key = "├ 󰜬 DE";
                keyColor = "blue";
              }
              {
                type = "wm";
                key = "├ 󰨇 Window Manager";
                keyColor = "blue";
              }
              {
                type = "lm";
                key = "├ 󰧨 Login Manager";
                keyColor = "blue";
              }
              {
                type = "wmtheme";
                key = "├ 󰉼 WM Theme";
                keyColor = "blue";
              }
              {
                type = "theme";
                key = "├ 󰉼 Theme";
                keyColor = "blue";
              }
              {
                type = "icons";
                key = "├ 󰸉 Icons";
                keyColor = "blue";
              }
              {
                type = "font";
                key = "├ 󰛖 Font";
                keyColor = "blue";
              }
              {
                type = "terminal";
                key = "└ 󰆍 Terminal";
                keyColor = "blue";
              }
              "break"
              {
                type = "host";
                key = " 󰌢 Host";
                keyColor = "green";
              }
              {
                type = "cpu";
                key = "├ 󰘚 CPU";
                keyColor = "green";
                temp = true;
              }
              {
                type = "gpu";
                key = "├ 󰢮 GPU";
                keyColor = "green";
              }
              {
                type = "memory";
                key = "├ 󰍛 Memory";
                keyColor = "green";
              }
              {
                type = "disk";
                key = "├ 󰋊 Disk";
                keyColor = "green";
              }
              {
                type = "display";
                key = "└ 󰍹 Display";
                keyColor = "green";
              }
              "break"
              {
                type = "colors";
                symbol = "circle";
              }
            ];
          };
        };

        fd.enable = true;

        firefox = {
          enable = gui;
          package = inputs."zen-browser".packages.${system}.zen-browser;
          configPath = ".mozilla/firefox";
          profiles.myuser = {
            isDefault = true;
            id = 0;
            settings = {
              "gfx.webrender.all" = true;
              "webgl.force-enabled" = true;
              "webgl.msaa-force" = true;
              "browser.backspace_action" = 0;
              "browser.download.alwaysOpenPanel" = false;
              "services.sync.prefs.sync.browser.uiCustomization.state" = true;
              "browser.sessionstore.restore_pinned_tabs_on_demand" = true;
              "toolkit.legacyUserProfileCustomizations.stylesheets" = true;
            };
            userChrome = builtins.readFile ../../dotfiles/firefox/firefox_userchrome.css;
          };
        };

        fzf = {
          enable = true;
          enableBashIntegration = true;
          historyWidget.command = "";
          changeDirWidget = {
            options = [
              "--preview '${pkgs.eza}/bin/eza --tree --color=always \"{}\" | head -200'"
            ];
            command = "fd --type d";
          };
          fileWidget = {
            command = "fd --type file --hidden --no-ignore-vcs";
            options = [
              "--preview '${pkgs.bat}/bin/bat \"{}\" --style=changes,header-filename,numbers,snip,rule --paging always --force-colorization'"
            ];
          };
        };

        gh = {
          enable = true;
          extensions = [
            pkgs.gh-dash
            pkgs.gh-poi
            pkgs.gh-stack
          ];
          gitCredentialHelper.enable = true;
          settings.aliases = {
            web = "repo view --web";
          };
        };

        ghostty = {
          enable = gui;
          settings = {
            background-opacity = 0.85;
            bold-is-bright = true;
            clipboard-paste-protection = false;
            command = "bash --login";
            confirm-close-surface = true;
            copy-on-select = "clipboard";
            cursor-click-to-move = false;
            cursor-style = "block";
            cursor-style-blink = false;
            shell-integration-features = "no-cursor";
            term = "kitty";
            unfocused-split-opacity = 1.0;
            window-decoration = false;
            keybind = [
              "ctrl+shift+,=unbind"
              "ctrl+alt+shift+,=reload_config"
            ];
            # scrollbar = "system";
          };
        };

        git = {
          enable = true;
          signing = {
            format = "openpgp";
            key = "98BD7E80842C97BA";
            signByDefault = false;
          };
          settings = lib.mkForce [
            {
              user = {
                name = config.customGit.userName;
                email = config.customGit.userEmail;
              };
              checkout.defaultRemote = "origin";
              color = {
                diff = "auto";
                ui = true;
              };
              init.defaultBranch = "main";
              core.editor = "emacsclient --create-frame";
              pull.rebase = false;
              push.autoSetupRemote = true;
              # credential.helper = "libsecret"; # Keep your existing system helper
              alias = {
                adog = "log --all --decorate --oneline --graph";
                plog = "log --all --color --graph --pretty=format:'%Cred%h%Creset -%C(yellow)%d%Creset %s %Cgreen(%cr) %C(bold blue)<%an>%Creset' --abbrev-commit --branches";
                ignore-change = "update-index --assume-unchanged";
                unstage = "restore --staged";
                wt = "!git-worktree-cd";
              };

              credential = {
                "https://gitlab.com".helper = "!${pkgs.glab}/bin/glab auth git-credential";
                "https://github.com".helper = "!${pkgs.gh}/bin/gh auth git-credential";
                "https://gist.github.com".helper = "!${pkgs.gh}/bin/gh auth git-credential";
              };
            }

          ];
        };

        gpg.enable = true;

        hwatch.enable = true;

        jq = {
          enable = true;
        };

        jqp.enable = true;

        keepassxc = {
          enable = gui;
          autostart = false;
          package = pkgs.keepassxc;
        };

        navi = {
          enable = true;
          settings.cheats.paths = [
            "${inputs.navi-cheats-src}"
            "${inputs.navi-tldr-pages-src}"
          ];
        };

        nh = {
          enable = true;
          flake = "${config.home.homeDirectory}/.config/home-manager";
        };

        nix-index-database.comma.enable = true;

        nix-index.enable = true;

        nix-init.enable = true;

        nix-search-tv = {
          enable = true;
          settings = {
            update_interval = "12h";
          };
        };

        # The log is ~/.cache/noctalia/noctalia.log, not the journal. Only the log
        # reports a bar widget that does not exist ("unknown widget"):
        # `noctalia config validate` accepts it.
        # ~/.local/state/noctalia/settings.toml overrides these settings.
        # `noctalia config export merged` prints the result.
        # Do not run `noctalia theme --builtin-config` in your real home: it writes
        # every shipped template, not only builtin_ids.
        noctalia = lib.mkIf gui {
          enable = true;
          systemd.enable = false;
          # Upstream's critical-notification outline is 1px, invisible in practice.
          # Drop once noctalia makes the toast border width configurable.
          # package = pkgs.noctalia.overrideAttrs (prev: {
          #   postPatch = (prev.postPatch or "") + ''
          #     substituteInPlace src/shell/notification/notification_toast.cpp \
          #       --replace-fail "? Style::borderWidth : 0.0F" "? 1.0F : 0.0F"
          #   '';
          # });
          settings = {
            shell = {
              avatar_path = "${config.home.homeDirectory}/.face";
              show_location = true;
            };

            wallpaper = {
              enabled = true;
              directory = "${config.xdg.configHome}/variety/Downloaded";
              fill_mode = "crop";
              transition_on_startup = false;
              automation = {
                enabled = false;
                recursive = true;
              };
            };

            theme = {
              mode = "auto";
              source = "wallpaper";
              wallpaper_scheme = "muted";
              templates = {
                builtin_ids = [
                  "gtk3"
                  "gtk4"
                  "kcolorscheme"
                  "kitty"
                  "niri"
                  "qt"
                ];
                community_ids = [
                  "vicinae"
                  "yazi"
                  "zen-browser"
                ];
              };
            };

            notification.enable_daemon = true;

            location = {
              auto_locate = true;
              address = "Copenhagen";
            };

            weather = {
              enabled = true;
              unit = "celsius";
              effects = true;
            };

            backdrop.enabled = false;

            bar.main = {
              position = "top";
              background_opacity = 0.0;
              radius = 12;
              margin_ends = 4;
              margin_edge = 0;
              padding = 2;
              widget_spacing = 6;
              scale = 1.0;
              reserve_space = true;
              capsule = true;
              capsule_opacity = 1.0;
              start = [
                "clock"
                "sysmon-cpu"
                "sysmon-ram"
                "active_window"
                "media"
              ];
              center = [ "group:mid" ];
              end = [ "group:right" ];
              capsule_group = [
                {
                  id = "mid";
                  members = [ "workspaces" ];
                  opacity = 1.0;
                  padding = 6.0;
                  radius = 12.0;
                }
                {
                  id = "right";
                  members = [
                    "tray"
                    "notifications"
                    "battery"
                    "input-volume"
                    "volume"
                    "brightness"
                    "bluetooth"
                    "control-center"
                    "session"
                  ];
                  opacity = 1.0;
                  padding = 6.0;
                  radius = 12.0;
                }
              ];
            };

            widget = {
              clock = {
                type = "clock";
                format = "{:%H:%M %d/%m/%y}";
              };
              input-volume = {
                type = "volume";
                device = "input";
              };
              sysmon-cpu = {
                type = "sysmon";
                stat = "cpu_usage";
              };
              sysmon-ram = {
                type = "sysmon";
                stat = "ram_used";
              };
            };
          };
        };

        rclone = {
          enable = true;
        };

        readline = {
          enable = true;
          extraConfig = ''
            $include /etc/inputrc
          '';
          variables = {
            completion-ignore-case = true;
            completion-prefix-display-length = 3;
            mark-symlinked-directories = true;
            show-all-if-ambiguous = true;
            show-all-if-unmodified = true;
          };
        };

        ssh = {
          enable = true;
          enableDefaultConfig = false;
          includes = [ "~/.ssh/local_config" ];
          # extraOptionOverrides = lib.optionalAttrs config.customSsh.enableKeepassxc {
          #   ProxyCommand = "$HOME/.ssh/keepassxc-prompt %h %p";
          # };

          # settings."netbird-ssh-no-mux" = lib.hm.dag.entryBefore [ "*" ] {
          #   header = ''Match exec "${pkgs.netbird}/bin/netbird ssh detect %h %p"'';
          #   ControlMaster = "no";
          #   ControlPath = "none";
          #   ControlPersist = "no";
          # };

          settings."*.computerome.dk" = lib.hm.dag.entryBefore [ "*" ] {
            PubkeyAuthentication = "no";
            ForwardAgent = false;
          };

          settings."*" = {
            ForwardAgent = true;
            AddKeysToAgent = "yes";
            ControlMaster = "auto";
            ControlPath = "~/.ssh/sockets/%r@%h-%p";
            # Bounded, not "yes": a master whose netbird tunnel dies never notices
            # (ServerAlive* does not reap it through the ProxyCommand pipe), so an
            # infinite master stays broken forever. Expire instead.
            ControlPersist = "10m";
            ServerAliveInterval = 30;
            ServerAliveCountMax = 3;
          };
        };

        starship = {
          enable = true;
          settings = builtins.fromTOML (builtins.readFile ../../dotfiles/starship/starship.toml);
        };

        terma.enable = true;

        tmux = {
          enable = true;
          clock24 = true;
          baseIndex = 1;
          escapeTime = 1;
          terminal = "tmux-256color";
          focusEvents = true;
          extraConfig = builtins.readFile ../../dotfiles/tmux/tmux.conf;
          plugins = [
            {
              plugin = pkgs.tmuxPlugins.dotbar;
              extraConfig = ''
                set -ag update-environment " SSH_CLIENT SSH_CONNECTION"
                run-shell 'set -- $SSH_CLIENT; client_ip=$1; client_source_port=$2; ssh_server_port=$3; if [ -z "$client_ip" ]; then set -- $SSH_CONNECTION; client_ip=$1; client_source_port=$2; ssh_server_port=$4; fi; tmux set -g @tmux-net-client-host "$client_ip"; tmux set -g @tmux-net-client-source-port "$client_source_port"; tmux set -g @tmux-net-ssh-server-port "$ssh_server_port"; tmux set -g @tmux-net-timeout "1"'
                run-shell '${tmuxScripts.hostColor}/bin/tmux-host-color'
                setw -g automatic-rename on
                setw -g automatic-rename-format "#(${tmuxScripts.windowLabel}/bin/tmux-window-label '#{pane_current_path}' '#{pane_current_command}')"
                set -g @tmux-dotbar-bg default
                set -g @tmux-dotbar-session-text " #H "
                set -g status-left-length 80
                set -g @tmux-dotbar-status-left '#[bg=default]#{?client_prefix,#[fg=#95E6CB]#[bg=#95E6CB]#[fg=#0B0E14]#[bold]#{?#{@tmux-net-client-host},󰌘 #H,#H}#[nobold]#[bg=default]#[fg=#95E6CB],#{?#{@tmux-net-client-host},#[fg=#{@host-color}]#[bold] 󰌘 #H #[nobold],#[fg=#565B66] #H }}#[bg=default]#[fg=#565B66]'
                set -g @tmux-dotbar-window-status-format " #W "
                set -g @tmux-dotbar-right true
                set -g @tmux-dotbar-status-right-text " #(${tmuxScripts.netStatus}/bin/tmux-net-status) "
                set -g @tmux-dotbar-ssh-enabled true
                set -g @tmux-dotbar-ssh-icon-only false
              '';
            }
          ];
        };

        uv = {
          enable = true;
          settings = {
            python-preference = "managed";
          };
        };

        vicinae = {
          enable = gui;
          package = pkgs.vicinae;
          systemd.enable = true;
          extensions = [
            inputs.vicinae-extensions.packages.x86_64-linux.niri-monitors
            inputs.vicinae-extensions.packages.x86_64-linux.html-symbol-finder
            (config.lib.vicinae.mkExtension {
              name = "nix-find";
              src = ../../dotfiles/vicinae/nix-find;
            })
          ];
        };

        wallust.enable = gui;

        yazi = {
          enable = true;
          shellWrapperName = "y";
          theme.flavor = lib.mkIf gui {
            dark = "noctalia";
            light = "noctalia";
          };
        };

        zoxide = {
          enable = true;
          enableBashIntegration = true;
          options = [ "--cmd cd" ];
        };
        # keep-sorted end
      };

      # Home shell aliases
      home.shellAliases = {
        # keep-sorted start
        ",," = ''f(){ p=$(${pkgs.comma}/bin/, -x "$1") && shift && sudo "$p" "$@"; }; f'';
        cat = "bat";
        cdd = ''f(){ [ -d "$1" ] && cd "$1" || { [ -f "$1" ] && cd "$(dirname "$1")"; } || echo "No such file or directory"; }; f'';
        dcup = "docker compose up --remove-orphans";
        dcview = "docker compose config | bat -l yml";
        df = "duf --hide special";
        dk = "dragon-drop --keep";
        dx = "dragon-drop --and-exit";
        ec = ''f(){ if [ -n "''${DISPLAY:-}''${WAYLAND_DISPLAY:-}" ]; then emacsclient --no-wait --reuse-frame "$@"; else emacsclient -nw "$@"; fi; }; f'';
        grep = "grep --color=auto";
        noctalia-reload = "noctalia msg config-reload";
        onefetch = "onefetch -E --nerd-fonts --no-color-palette";
        open = "xdg-open";
        plasma-restart = "systemctl restart --user plasma-plasmashell";
        q = "qalc";
        rm = "rm -I";
        rsync = "rsync --partial -v --info=progress2";
        tldr = ''tldr_wrapper() { tldr "$1" || man "$1" | bat -l man -p; } && tldr_wrapper'';
        # keep-sorted end
      };

      nix = {
        package = pkgs.nix;
        settings = {
          substituters = [
            "https://cache.nixos.org/"
            "https://jakob1379.cachix.org"
            "https://cache.numtide.com"
          ];
          trusted-public-keys = [
            "cache.nixos.org-1:6NCHdD59X431o0gWypbMrAURkbJ16ZPMQFGspcDShjY="
            "jakob1379.cachix.org-1:BGOTkTeW2DuuYzV6PJ1VlLwGNYRgPLHfKukS6XyxDm0="
            "niks3.numtide.com-1:DTx8wZduET09hRmMtKdQDxNNthLQETkc/yaX7M4qK0g="
          ];
          max-jobs = 4;
          experimental-features = [
            "nix-command"
            "flakes"
          ];
        };
        gc = {
          automatic = true;
          dates = "weekly";
          options = "--delete-older-than 14d";
        };
      };

      qt.enable = gui;

      xdg = {
        configFile = lib.mkMerge [
          # install.sh bootstraps this file before the first switch; take it over.
          { "nix/nix.conf".force = true; }
          (lib.mkIf gui {
            "mimeapps.list".force = true;
            "yazi/theme.toml".force = true;
            # The ghostty HM module writes the unit via xdg.configFile, which
            # bypasses HM's systemd handling, so its [Install] section is never
            # realised. Wire it up so the instance is warm before the first
            # Mod+Return instead of costing ~1.8s on the first launch.
            "systemd/user/graphical-session.target.wants/app-com.mitchellh.ghostty.service".source =
              "${config.programs.ghostty.package}/share/systemd/user/app-com.mitchellh.ghostty.service";
          })
        ];
        mimeApps = {
          enable = gui;
          defaultApplications = {
            "application/x-directory" = [ "org.kde.dolphin.desktop" ];
            "application/xhtml+xml" = [ "zen.desktop" ];
            "inode/directory" = [ "org.kde.dolphin.desktop" ];
            "text/html" = [ "zen.desktop" ];
            "x-scheme-handler/file" = [ "org.kde.dolphin.desktop" ];
            "x-scheme-handler/http" = [ "zen.desktop" ];
            "x-scheme-handler/https" = [ "zen.desktop" ];
          };
        };
        terminal-exec = {
          enable = gui;
          settings.default = [ "com.mitchellh.ghostty.desktop" ];
        };
        autostart = {
          enable = gui;
          entries = [ "${pkgs.netbird-ui}/share/applications/netbird.desktop" ];
        };
      };

    };
}
