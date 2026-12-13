#!/usr/bin/env bash
# Live CLI smoke test. Run from the checkout with PYTHONPATH=.
set -euo pipefail

video="${VIDEO_URL:-dQw4w9WgXcQ}"
video_itag="${VIDEO_ITAG:-18}"
audio_itag="${AUDIO_ITAG:-140}"
delay="${DELAY:-1}"
connection_args=()

while (($#)); do
    case "$1" in
        --proxy|--cookies)
            if (($# < 2)); then
                echo "$1 requires a value" >&2
                exit 2
            fi
            connection_args+=("$1" "$2")
            shift 2
            ;;
        *)
            echo "Usage: $0 [--proxy URL] [--cookies FILE]" >&2
            exit 2
            ;;
    esac
done

tmp_dir="$(mktemp -d)"
trap 'rm -rf -- "$tmp_dir"' EXIT

cli() {
    python3 -m aytube "$@" "${connection_args[@]}"
}

check_json() {
    local command="$1"
    local expected="$2"
    shift 2
    echo "Checking $command JSON"
    cli "$command" "$@" --json > "$tmp_dir/$command.json"
    python3 - "$tmp_dir/$command.json" "$expected" <<'PY'
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
expected = sys.argv[2]
if expected.isdigit():
    assert result["itag"] == int(expected), result["itag"]
    assert urlsplit(result["url"]).scheme == "https"
elif expected == "info":
    assert result["title"]
elif expected == "batch":
    assert result and all(entry["success"] and Path(entry["path"]).stat().st_size > 0 for entry in result)
elif expected == "nonempty-list":
    assert isinstance(result, list) and result
else:
    assert isinstance(result, {"dict": dict, "list": list}[expected])
PY
    sleep "$delay"
}

python3 -m aytube --help > /dev/null
python3 -m aytube --version
python3 -m aytube show > /dev/null
check_json info info "$video"
check_json list nonempty-list "$video"
check_json get "$video_itag" "$video" -f "$video_itag"
check_json get "$audio_itag" "$video" -a -f "$audio_itag"
check_json search nonempty-list "lofi hip hop" -N 5
check_json subs dict "$video"
check_json chapters list "$video"
check_json related list "$video" -N 5

echo "Checking thumbnail download"
cli thumb "$video" -o "$tmp_dir/thumb.jpg" --quiet
test -s "$tmp_dir/thumb.jpg"

echo "Checking video and audio downloads"
cli download "$video" -f "$video_itag" -o "$tmp_dir/video.mp4" --quiet
cli download "$video" -a -f "$audio_itag" -o "$tmp_dir/audio.m4a" --quiet
test -s "$tmp_dir/video.mp4"
test -s "$tmp_dir/audio.m4a"

echo "Checking resume against the complete download"
head -c 1024 "$tmp_dir/video.mp4" > "$tmp_dir/resumed.mp4"
cli resume "$video" -f "$video_itag" -o "$tmp_dir/resumed.mp4" --quiet
cmp "$tmp_dir/video.mp4" "$tmp_dir/resumed.mp4"

printf '%s\n' '# AyTube smoke test' "$video" > "$tmp_dir/urls.txt"
check_json batch batch "$tmp_dir/urls.txt" -f "$video_itag" -n 2 -o "$tmp_dir/batch"

echo "All live CLI checks passed."
