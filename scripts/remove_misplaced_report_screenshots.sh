#!/usr/bin/env bash
# Removes crawl report screenshots ({report_id}.png) from:
#   - <repo>/static/         (nginx)
#   - <repo>/crawler/static/ (legacy worker copies)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DRY_RUN=0
TARGET_DIRS=()

usage() {
    echo "Usage: $(basename "$0") [--dry-run] [--directory PATH]..."
    echo "  Deletes report screenshot files named <report_id>.png only (prompts for confirmation)."
    echo "  Default directories: <repo>/static and <repo>/crawler/static"
    exit "${1:-0}"
}

format_size() {
    local bytes="$1"
    if command -v numfmt >/dev/null 2>&1; then
        numfmt --to=iec-i --suffix=B "$bytes"
    else
        echo "${bytes} bytes"
    fi
}

file_size_bytes() {
    local file="$1"
    if stat --version >/dev/null 2>&1; then
        stat -c '%s' "$file"
    else
        stat -f '%z' "$file"
    fi
}

collect_report_screenshots() {
    local dir="$1"
    local -n _out_files="$2"
    local -n _out_bytes="$3"

    if [[ ! -d "$dir" ]]; then
        echo "Skip (not found): $dir"
        return 0
    fi

    local dir_count=0
    local dir_bytes=0
    shopt -s nullglob
    for file in "$dir"/[0-9]*.png; do
        local base
        base="$(basename "$file")"
        if [[ ! "$base" =~ ^[0-9]+\.png$ ]]; then
            continue
        fi
        if [[ ! -f "$file" ]]; then
            continue
        fi
        local size
        size="$(file_size_bytes "$file")"
        _out_files+=("$file")
        _out_bytes=$((_out_bytes + size))
        dir_bytes=$((dir_bytes + size))
        dir_count=$((dir_count + 1))
    done
    shopt -u nullglob

    echo "Directory:  $dir"
    echo "Files:      $dir_count"
    echo "Total size: $(format_size "$dir_bytes")"
    echo ""
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --directory)
            TARGET_DIRS+=("${2:?missing path after --directory}")
            shift 2
            ;;
        -h|--help)
            usage 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage 1
            ;;
    esac
done

if [[ ${#TARGET_DIRS[@]} -eq 0 ]]; then
    TARGET_DIRS=("$ROOT/static" "$ROOT/crawler/static")
fi

files=()
total_bytes=0
echo "Scanning for report screenshot PNGs..."
echo ""
for dir in "${TARGET_DIRS[@]}"; do
    collect_report_screenshots "$dir" files total_bytes
done

count="${#files[@]}"
if [[ "$count" -eq 0 ]]; then
    echo "No report screenshot PNGs found."
    exit 0
fi

echo "Overall: $count file(s), $(format_size "$total_bytes")"

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo ""
    echo "Dry run — would delete:"
    for file in "${files[@]}"; do
        echo "  $file"
    done
    exit 0
fi

echo ""
read -r -p "Delete these $count file(s)? [y/N] " confirm
if [[ ! "$confirm" =~ ^[yY]$ ]]; then
    echo "Aborted."
    exit 0
fi

echo "Deleting..."
for file in "${files[@]}"; do
    rm -f "$file"
done
echo "Deleted $count file(s), freed $(format_size "$total_bytes")."