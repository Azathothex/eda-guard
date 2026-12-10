#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  printf 'usage: ROLLBACK.sh target-copy.esch2\n' >&2
  exit 64
fi
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
case "$1" in
  /*|[A-Za-z]:/*) target_copy=$1 ;;
  *) target_copy=$(pwd)/$1 ;;
esac
test -f "$script_dir/BASELINE.esch2"
test -f "$target_copy"
cp "$script_dir/BASELINE.esch2" "$target_copy"
printf 'restored pristine schematic bytes\n'
