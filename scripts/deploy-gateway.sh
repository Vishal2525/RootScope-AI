#!/usr/bin/env bash
# Run from the existing RootScope Codespace after the main image publish succeeds.
set -euo pipefail
set +x
umask 077
cd "$(git rev-parse --show-toplevel)"
config="$HOME/.config/rootscope"
base=compose.cloud.yaml
[[ -s "$base" && -s "$config/cloud.env" ]] || { echo "Existing cloud configuration required."; exit 1; }
[[ "${CODESPACE_NAME:-}" == friendly-halibut-j4g76p75w7xfqx6j ]] || { echo "Vercel is configured for a different Codespace."; exit 1; }
sha=$(git rev-parse HEAD)
image="ghcr.io/vishal2525/rootscope-frontend:$sha"
dc=(docker compose -p rootscope-cloud --env-file "$config/cloud.env" -f "$base")
[[ -n "$("${dc[@]}" ps -q backend)" ]] || { echo "Start the existing backend first."; exit 1; }
"${dc[@]}" exec -T backend python -c 'import os,sys; sys.exit("Disable DEV_EMAIL before exposing this application.") if os.getenv("DEV_EMAIL") == "1" or os.getenv("ROOTSCOPE_ENV") == "development" else None'
docker pull "$image"
docker run --rm --network none --entrypoint sh "$image" -ec 'test -x /docker-entrypoint.d/40-rootscope-origin.sh'
echo "Keep port 8080 PRIVATE during setup."
read -rsp "Paste the Vercel Production ORIGIN_SECRET (hidden): " key
echo
[[ "$key" =~ ^[a-f0-9]{64}$ ]] || { echo "Expected 64 lowercase hex characters."; exit 1; }
backup=$(mktemp -d "$config/gateway-backup.XXXXXXXX")
cp "$base" "$backup/compose.cloud.yaml"
secret="$config/gateway.env"
if [[ -f "$secret" ]]; then cp "$secret" "$backup/gateway.env"; fi
echo "Configuration backup: $backup"
printf 'ORIGIN_SECRET=%s\n' "$key" > "$backup/new.env"
mv "$backup/new.env" "$secret"
python3 - "$base" "$image" <<'PY'
import re,sys
from pathlib import Path
p=Path(sys.argv[1])
s=p.read_text()
if 'ROOTSCOPE_LOCAL_DIRECT_API' in s:
    raise SystemExit("Remove the local bypass from the cloud file before proceeding.")
s,n=re.subn(r'(?m)^    image: ghcr\.io/vishal2525/rootscope-frontend:[\w.-]+[ \t]*$', '    image: '+sys.argv[2], s)
if n!=1:
    raise SystemExit("Unexpected frontend image configuration. No services changed.")
if s.count("\n  frontend:\n")!=1:
    raise SystemExit("Expected one frontend service.")
section=re.split(r'(?m)^  [\w-]+:|^\w',s.split('\n  frontend:\n',1)[1])[0]
if 'gateway.env' not in section:
    if 'env_file:' in section or 'ORIGIN_SECRET' in section:
        raise SystemExit("Existing frontend environment requires manual review.")
    s=s.replace('\n  frontend:\n','\n  frontend:\n    env_file:\n      - ${HOME}/.config/rootscope/gateway.env\n',1)
p.write_text(s)
PY
"${dc[@]}" config --quiet
"${dc[@]}" up -d --no-deps --no-build --wait --wait-timeout 120 frontend
url=http://127.0.0.1:8080/api/health
[[ "$(curl -sS -o /dev/null -w '%{http_code}' "$url")" == 403 ]] || { echo "Direct access check failed. Keep 8080 private."; exit 1; }
printf 'X-Origin-Secret: %s\n' "$key" | curl -fsS -H @- "$url" | python3 -c 'import sys,json; assert json.load(sys.stdin)["status"]=="ok"'
unset key
echo "Gateway verified. Direct request returned 403 and authorized health returned ok."
