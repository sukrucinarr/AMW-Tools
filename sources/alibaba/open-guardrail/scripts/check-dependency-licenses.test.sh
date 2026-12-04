#!/bin/sh
# A failed dependency query must never pass by emitting a matching partial graph.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
temporary=$(mktemp -d)
trap 'rm -rf "$temporary"' EXIT
trap 'exit 1' HUP INT TERM
mkdir -p "$temporary/third_party" "$temporary/bin"
cd "$temporary"
cat > third_party/go-modules.tsv <<'INVENTORY'
module|version|scope|license|status
example.com/runtime|v1.0.0|runtime|MIT|allowed
example.com/tool|v1.0.0|tool|MIT|allowed
INVENTORY
cat > bin/go <<'STUB'
#!/bin/sh
case "$*" in
  *oapi-codegen/v2/cmd*) target=tool; scope=tool ;;
  *) target="$GOOS/$GOARCH"; scope=runtime ;;
esac
if test "${BARE_MODULE:-}" = 1; then
  printf '%s|v1.0.0|%s\n' "$MODULE_ROOT" "$scope"
else
  printf '%s/%s|v1.0.0|%s\n' "${MODULE_ROOT:-example.com}" "$scope" "$scope"
fi
if test "${FAIL_TARGET:-}" = "$target"; then exit 7; fi
STUB
chmod +x bin/go
PATH="$temporary/bin:$PATH" sh "$root/scripts/check-dependency-licenses.sh"
for target in linux/amd64 linux/arm64 darwin/amd64 darwin/arm64 tool; do
  if PATH="$temporary/bin:$PATH" FAIL_TARGET="$target" sh "$root/scripts/check-dependency-licenses.sh" >output 2>&1; then
    echo "failed dependency query was accepted: $target" >&2
    exit 1
  fi
  grep -q 'cannot inspect' output
done

cp third_party/go-modules.tsv "$temporary/base-inventory"
printf '# Synthetic rules\ndomain:private-build.example\nword:review\n' > "$temporary/reference-rules.txt"
for module_root in private-build.example service.internal; do
  bare_module=0
  if test "$module_root" = service.internal; then bare_module=1; fi
  if test "$bare_module" = 1; then
    printf 'module|version|scope|license|status\n%s|v1.0.0|runtime|MIT|allowed\n%s|v1.0.0|tool|MIT|allowed\n' "$module_root" "$module_root" > third_party/go-modules.tsv
  else
    sed "s/example.com/$module_root/g" "$temporary/base-inventory" > third_party/go-modules.tsv
  fi
  if test "$module_root" = service.internal; then
    if PATH="$temporary/bin:$PATH" MODULE_ROOT="$module_root" BARE_MODULE="$bare_module" sh "$root/scripts/check-dependency-licenses.sh" >output 2>&1; then
      echo "non-public dependency was accepted: $module_root" >&2
      exit 1
    fi
  else
    if REFERENCE_RULES_FILE="$temporary/reference-rules.txt" PATH="$temporary/bin:$PATH" MODULE_ROOT="$module_root" BARE_MODULE="$bare_module" sh "$root/scripts/check-dependency-licenses.sh" >output 2>&1; then
      echo "fictional reference rule was ignored" >&2
      exit 1
    fi
  fi
  grep -q 'non-public module path found' output
done

printf 'example.com/reviewable|v1.0.0|runtime\n' > "$temporary/reference"
"${PYTHON:-python3}" "$root/scripts/package_archive.py" --check-reference-file "$temporary/reference"
if REFERENCE_RULES_FILE="$temporary/missing-rules.txt" PATH="$temporary/bin:$PATH" sh "$root/scripts/check-dependency-licenses.sh" >output 2>&1; then
  echo "missing explicit reference rules passed the dependency gate" >&2
  exit 1
fi
