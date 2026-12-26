#!/bin/sh
set -eu
umask 077
conf=/etc/nginx/rootscope-origin.inc
if [ -n "${ORIGIN_SECRET:-}" ]; then
    case "$ORIGIN_SECRET" in
        *[!0-9a-f]*) echo "Invalid origin secret format" >&2; exit 1 ;;
    esac
    if [ "${#ORIGIN_SECRET}" -ne 64 ]; then
        echo "Expected 64 lowercase hex characters in ORIGIN_SECRET" >&2
        exit 1
    fi
    printf 'if ($http_x_origin_secret != "%s") { return 403; }\n' "$ORIGIN_SECRET" > "$conf"
elif [ "${ROOTSCOPE_LOCAL_DIRECT_API:-0}" = 1 ]; then
    printf '# Local direct access enabled\n' > "$conf"
else
    echo "ORIGIN_SECRET missing. API requests will be denied." >&2
    printf 'return 403;\n' > "$conf"
fi
