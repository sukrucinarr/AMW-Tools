#!/usr/bin/env bash
# Progress of a benchmark run:  watch -n 5 bash bench/progress.sh
cd "$(dirname "$0")/results" 2>/dev/null || { echo "no results yet"; exit 0; }
bar() {  # done total
  local w=30 n=$(( $2 > 0 ? $1 * 30 / $2 : 0 ))
  printf '[%s%s] %3d%%  %d/%d' "$(printf '%*s' "$n" '' | tr ' ' '#')" "$(printf '%*s' $((w - n)) '' | tr ' ' '.')" $(( $2 > 0 ? $1 * 100 / $2 : 0 )) "$1" "$2"
}
echo "kicad-splitplane benchmark   $(date +%T)"
if pgrep -f "^[^ ]*python[^ ]* [^ ]*regress[.]py" >/dev/null; then echo "  safety check (400 boards against 0.6.0): running, no counter"; fi
for name in planted walled random real; do
  f=$name.log
  if [ ! -f "$f" ]; then printf '  %-8s waiting\n' "$name"; continue; fi
  if grep -aq "instances (\|boards, " "$f"; then printf '  %-8s %s  done\n' "$name" "$(bar 1 1 | cut -d' ' -f1)"; continue; fi
  last=$(grep -aoE '^[0-9]+/[0-9]+' "$f" | tail -1)
  printf '  %-8s %s\n' "$name" "$(bar "${last%/*}" "${last#*/}" 2>/dev/null || echo starting)"
done
if pgrep -f "(splitbench|realboards|regress)[.]py" >/dev/null; then echo "status: RUNNING"; else echo "status: FINISHED (or stopped)"; fi
