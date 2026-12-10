#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  printf 'usage: ROLLBACK.sh target-copy.py\n' >&2
  exit 64
fi
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
test -f "$script_dir/BASELINE.py"
test -f "$1"
cp "$script_dir/BASELINE.py" "$1"
printf 'restored original runner bytes\n'
