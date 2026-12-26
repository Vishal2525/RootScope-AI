# Update the existing GitHub Codespace

The main push workflow publishes two GHCR images. It does not restart a Codespace.
Keep the Codespace port private. Run these Bash commands in the existing Codespace
after the merged commit has completed the Docker publish job successfully.

Start in the original Compose directory. Check the running project name with
`docker compose ls`. Use the same project name, base file and environment options
you already use, so the update retains your database, checkpoint mounts and secrets.
The example assumes the current deployment uses compose.cloud.yaml, a running
postgres service and a backend/.env file. Change the base command if yours differs.
Do not overwrite a Codespace-local compose.cloud.yaml or switch database volumes.

```bash
set -euo pipefail
git fetch origin main
export RELEASE_SHA="$(git rev-parse origin/main)"
base=(docker compose --env-file backend/.env -f compose.cloud.yaml)
"${base[@]}" ps
"${base[@]}" config --images
test -n "$("${base[@]}" ps -q postgres)"
umask 077
backup="$HOME/rootscope-$(date -u +%Y%m%d-%H%M%S)"
mkdir "$backup"
"${base[@]}" config --images > "$backup/previous-images.txt"
cat > "$backup/release.yaml" <<'YAML'
services:
  backend:
    image: ghcr.io/vishal2525/rootscope-backend:${RELEASE_SHA:?}
    environment:
      ROOTSCOPE_ENV: production
      DEV_EMAIL: "0"
  frontend:
    image: ghcr.io/vishal2525/rootscope-frontend:${RELEASE_SHA:?}
YAML
release=("${base[@]}" -f "$backup/release.yaml")
"${release[@]}" pull backend frontend
"${base[@]}" stop frontend backend
"${base[@]}" exec -T postgres pg_dump -U rootscope -d rootscope -Fc > "$backup/rootscope.dump"
"${base[@]}" exec -T postgres pg_restore -l < "$backup/rootscope.dump" > /dev/null
"${release[@]}" run --rm --no-deps backend python -m alembic upgrade head
"${release[@]}" up -d --no-build --wait backend frontend
"${release[@]}" exec -T frontend wget -qO- http://127.0.0.1/api/health
"${release[@]}" ps
```

Before stopping the old services, ensure you know their immutable image tags.
Back up mounted checkpoint storage while the backend is stopped. Keep backups
outside the repository and copy them to secure durable storage before deleting a
Codespace. For private images the Codespace must have package read access.

Open the forwarded frontend port in the Codespaces Ports panel. Check sign-in,
existing incidents and the new workspace activity endpoint. Do not enable
development email codes on a shared deployment. For subsequent restarts keep
using the release override. If needed, set RELEASE_SHA to the previous published
SHA and repeat the pull and up commands with the same override. The new migrations
are additive. Avoid downgrading the database as this discards account and file data.
