<!-- START doctoc generated TOC please keep comment here to allow auto update -->
<!-- DON'T EDIT THIS SECTION, INSTEAD RE-RUN doctoc TO UPDATE -->

- [Nix config](#nix-config)
  - [Quick start](#quick-start)
  - [Layout](#layout)
  - [Main outputs](#main-outputs)
  - [Google Drive backup](#google-drive-backup)
  - [TPM disk unlock](#tpm-disk-unlock)

<!-- END doctoc generated TOC please keep comment here to allow auto update -->

# Nix config

<p align="center">
  <img src=".github/assets/flake-graph.svg" width="920" alt="Flake inputs such as nixpkgs and home-manager flow through flake.nix into the NixOS hosts and Home Manager profiles">
</p>

Personal Nix flake for NixOS systems, Home Manager profiles, dotfiles, and
custom helper scripts.

## Quick start

```bash
git clone https://github.com/jakob1379/nix-config.git
cd nix-config
./install.sh
nix develop
```

Useful commands:

```bash
nix fmt
nix flake show
```

## Layout

- `flake.nix` — flake entrypoint, outputs, checks, dev shell
- `home/` — Home Manager profiles, shared modules, per-system overrides
- `nixos/` — NixOS hosts, shared defaults, user modules
- `dotfiles/` — editor, shell, browser, terminal, and desktop configs
- `bin/` — custom helper commands wrapped into packages
- `tests/` — end-to-end checks and NixOS VM tests. `nix flake check` runs all of
  them (`nix build .#checks.x86_64-linux.vm-install` for the `install.sh` VM
  test alone). CI runs only the ones named in `.github/workflows/vm-test.yml`,
  so name a new check there too
- `scripts/` — supporting scripts for desktop, wallpaper, SSH, and shell
  workflows
- `lib/` — shared helpers used by flake outputs
- `overlays/` — package overlays
- `nix/` — repo checks and git hook configuration
- `archive/` — legacy/archived experiments

## Main outputs

- `homeConfigurations` — Home Manager profiles
- `nixosConfigurations` — NixOS host configs
- `packages` / `apps` — exported packages and runnable apps
- `packages.x86_64-linux.portable-shell` — static tmux and CLI tools (bat, eza,
  fd, fzf, ripgrep, starship, zoxide) plus the flyline bash module, with this
  config, for hosts without Nix:

  ```bash
  nix build .#packages.x86_64-linux.portable-shell
  ssh host 'mkdir -p ~/.local/portable ~/.config/tmux'
  rsync -rLc --chmod=u+w --delete result/ host:.local/portable/
  # once: ssh host 'ln -sfn ~/.local/portable/tmux.conf ~/.config/tmux/tmux.conf'
  # and add to the remote ~/.bashrc: . ~/.local/portable/bashrc
  ```

- `devShells.default` — development environment with hooks
- `formatter` / `checks` — formatting and validation

## Google Drive backup

`jsg@amd` backs up `~/` to `gdrive-private:backups/amd` every hour with restic
(`home/systems/amd.nix`). `/etc` and `/var/lib` are not backed up. The
repository password is in the keyring, so KeePassXC must be unlocked. If the
hourly job cannot get the password within 5 minutes, or either backup job fails,
you get a desktop notification. Keep a copy of the password off this machine:
without it the backup cannot be read.

To restore on a new machine, create the `gdrive-private` remote and enter the
existing password. Then restore by snapshot ID, because `latest` can already be
a backup of the new, empty home:

```bash
rclone config
keyring set restic gdrive-private
restic-gdrive-private snapshots
restic-gdrive-private restore <snapshot-id> --target ~/restored
```

## TPM disk unlock

Every LUKS device has `tpm2-device=auto` in its initrd crypttab
(`nixos/tpm-luks.nix`), so the TPM unlocks the disk and the passphrase stays as
the fallback. It does nothing until the TPM is enrolled once per machine:

1. From this repo, `nh os switch .` (the host's flake output, not `/etc/nixos`),
   so the installed initrd carries the option.
2. From this repo, enrol the devices in the host's `boot.initrd.luks.devices`
   and nothing else (needs LUKS2: `cryptsetup luksDump` shows `Version: 2`):

   ```bash
   for dev in $(nix eval --raw ".#nixosConfigurations.$(hostname).config.boot.initrd.luks.devices" \
     --apply 'd: toString (map (v: v.device) (builtins.attrValues d))'); do
     sudo systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7 "$dev"
     sudo cryptsetup luksDump "$dev" | grep -A2 Tokens # shows systemd-tpm2
   done
   ```

3. Reboot; it must reach the login screen without a prompt.

- No Secure Boot means PCR 7 protects a removed disk, not a stolen laptop: any
  OS booted on that machine gets the key.
- A change to the Secure Boot state or keys, including a dbx update from fwupd,
  changes PCR 7 and the TPM refuses. Type the passphrase, then rerun the loop
  with `--wipe-slot=tpm2` added to the enrol command.
