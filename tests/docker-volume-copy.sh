#!/usr/bin/env bash
set -euo pipefail

script=$(realpath "${1:-$(dirname "$0")/../bin/docker-volume-copy}")
work=$(realpath "$(mktemp -d)")
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bin" "$work/volumes/appdata" "$work/folder"
touch "$work/file"

stub() {
	printf '#!%s\n%s\n' "$BASH" "$2" >"$work/bin/$1"
	chmod +x "$work/bin/$1"
}
# shellcheck disable=SC2016
stub docker 'case "$1 $2" in
	"volume inspect") [[ -n $3 && -d $VOLUMES/$3 ]] || { echo "no such volume: $3" >&2; exit 1; } ;;
	run\ *) printf "%s\n" "$@" >"$RUN_LOG"; exit "${RUN_STATUS:-0}" ;;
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

runs() {
	local name=$1 from=$2 to=$3 options=() want flags=(--rm --read-only)
	shift 3
	while [[ $1 != -- ]]; do
		options+=("$1")
		shift
	done
	shift
	[[ -z ${STDIN:-} ]] || flags+=(-i)
	copy "$@" || fail "$name exited with an error"
	want=$(printf '%s\n' run "${flags[@]}" \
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
refuses 'an empty destination in a dry run' -n appdata ''
refuses 'a file as the source' ./file backup
refuses 'a file as the destination' appdata ./file
refuses 'a single argument' appdata
refuses 'a third name' appdata appdata backup

runs 'a volume to a new volume' \
	type=volume,src=appdata type=volume,src=backup -- appdata backup
runs 'a volume to a folder' \
	type=volume,src=appdata "type=bind,src=$work/folder" -- appdata ./folder
runs 'a folder to a volume' \
	"type=bind,src=$work/folder" type=volume,src=backup -- folder/ backup
runs 'rsync options' \
	type=volume,src=appdata type=volume,src=backup \
	-v --delete --inplace --exclude 'old -new dir' -- \
	-v --delete --inplace --exclude 'old -new dir' appdata backup
runs '-h with other options' \
	type=volume,src=appdata type=volume,src=backup -h -v -- -h -v appdata backup
for list in --exclude-from=- --files-from=/dev/stdin --exclude-from=/dev/fd/0 --files-from=/proc/self/fd/0 \
	'-f. -' --filter=._-; do
	STDIN=1 runs "$list" \
		type=volume,src=appdata type=volume,src=backup "$list" -- "$list" appdata backup
done
for value in '-finclude *.bin' -Tincoming '-f- bin'; do
	runs "$value into a missing volume" \
		type=volume,src=appdata type=volume,src=backup "$value" -- "$value" appdata backup
done
runs 'a filter with an n in it' \
	type=volume,src=appdata type=volume,src=backup --filter '- *.bin' -- --filter '- *.bin' appdata backup
STDIN=1 runs '--exclude-from -' \
	type=volume,src=appdata type=volume,src=backup --exclude-from - -- --exclude-from - appdata backup
for dry_run in -n -avn -nB1.5K '-nf- cache dir' --dry-run --list-only; do
	runs "$dry_run into a missing volume" \
		type=volume,src=appdata type=volume,readonly "$dry_run" -- "$dry_run" appdata backup
done
STDIN=1 runs 'a dry run with a list on stdin' \
	type=volume,src=appdata type=volume,readonly '-nf. -' -- '-nf. -' appdata backup
mkdir "$work/volumes/backup"
runs 'a dry run into an existing volume' \
	type=volume,src=appdata type=volume,src=backup -n -- -n appdata backup
copy -h appdata || fail '-h with a name did not print the help'
[[ ! -e $work/run ]] || fail '-h with a name reached docker run'
RUN_STATUS=23 copy appdata backup && fail 'a failed docker run did not fail'

echo "docker-volume-copy: all checks passed"
