#!/usr/bin/env bash
set -euo pipefail

script=$(realpath "${1:-$(dirname "$0")/../bin/docker-volume-copy}")
work=$(realpath "$(mktemp -d)")
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/volumes/appdata" "$work/folder"

stub() {
	printf '#!%s\n%s\n' "$BASH" "$2" >"$work/bin/$1"
	chmod +x "$work/bin/$1"
}
# shellcheck disable=SC2016
stub docker 'case "$1 $2" in
	"volume inspect") [[ -n $3 && -d $VOLUMES/$3 ]] || { echo "no such volume: $3" >&2; exit 1; } ;;
	run\ *) printf "%s\n" "$@" >"$RUN_LOG" ;;
	*) exit 1 ;;
esac'
stub rsync 'exit 1'

fail() {
	printf 'FAIL: %s\n' "$1" >&2
	cat "$work/err" >&2
	[[ ! -e $work/run ]] || cat "$work/run" >&2
	exit 1
}

copy() {
	rm -f "$work/run"
	(cd "$work" && PATH=$work/bin:$PATH VOLUMES=$work/volumes RUN_LOG=$work/run \
		"$BASH" "$script" "$@" >/dev/null 2>"$work/err")
}

refuses() {
	local name=$1
	shift
	if copy "$@"; then
		fail "$name did not fail"
	fi
	[[ -s $work/err ]] || fail "$name gave no error message"
	[[ ! -e $work/run ]] || fail "$name reached docker run"
}

# usage: runs <name> <source mount> <destination mount> <rsync options>... -- <arguments>...
runs() {
	local name=$1 from=$2 to=$3 options=() want
	shift 3
	while [[ $1 != -- ]]; do
		options+=("$1")
		shift
	done
	shift
	copy "$@" || fail "$name exited with an error"
	want=$(printf '%s\n' run --rm \
		--mount type=bind,src=/nix/store,dst=/nix/store,readonly \
		--mount "$from,dst=/from,readonly" \
		--mount "$to,dst=/to" \
		alpine "$work/bin/rsync" -aHAX --numeric-ids "${options[@]}" /from/ /to/)
	[[ $(<"$work/run") == "$want" ]] || fail "$name ran the wrong docker command"
}

refuses 'a missing source volume' apdata backup
refuses 'a missing source folder' ./missing backup
refuses 'a missing destination folder' appdata ./missing
refuses 'an empty destination' appdata ''
refuses 'a single argument' appdata

runs 'a volume to a new volume' \
	type=volume,src=appdata type=volume,src=backup -- appdata backup
runs 'a volume to a folder' \
	type=volume,src=appdata "type=bind,src=$work/folder" -- appdata ./folder
runs 'a folder to a volume' \
	"type=bind,src=$work/folder" type=volume,src=backup -- folder/ backup
runs 'rsync options' \
	type=volume,src=appdata type=volume,src=backup \
	-v --delete --exclude 'cache dir' -- -v --delete --exclude 'cache dir' appdata backup
for dry_run in -n -avn --dry-run; do
	runs "$dry_run into a missing volume" \
		type=volume,src=appdata type=volume "$dry_run" -- "$dry_run" appdata backup
done
mkdir "$work/volumes/backup"
runs 'a dry run into an existing volume' \
	type=volume,src=appdata type=volume,src=backup -n -- -n appdata backup

echo "docker-volume-copy: all checks passed"
