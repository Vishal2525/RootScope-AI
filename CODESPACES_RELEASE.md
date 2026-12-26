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

## Vercel gateway on Codespaces port 8080

Keep the Codespaces port private until the gateway checks pass. Generate one
random secret using `openssl rand -hex 32`. Store it as ORIGIN_SECRET in the
Vercel project's Production environment before deploying the main branch.
Do not prefix it with VITE_, commit it, print full Compose or Nginx configuration,
or put it in a frontend build argument. Leave preview deployments disconnected
from the live backend. Rotate the value on both sides if exposed.

After the gateway PR is merged and its main image publish succeeds, run the
following in the existing Codespace on main.

```bash
git pull --ff-only origin main
bash scripts/deploy-gateway.sh
```

Enter the same secret at the hidden prompt. The script checks the running
backend, saves the old configuration under ~/.config/rootscope, places the secret
in a separate frontend-only environment file and recreates only the Nginx
frontend. It deliberately keeps the verified backend release and database.
Do not copy the local compose.yaml direct-access option into the cloud file.
Only after direct access returns 403 and the authenticated gateway check passes,
set port 8080 to Public in the Codespaces Ports panel if you intend to offer
public access through Vercel. Leave every other port private.

Verify from outside the Codespace with these requests.

```bash
curl -i https://friendly-halibut-j4g76p75w7xfqx6j-8080.app.github.dev/api/health
curl -i https://rootscopeai.vercel.app/api/health
curl -i https://rootscopeai.vercel.app/api/auth/me
```

Expect 403, 200 with JSON status ok, and 401 respectively. Test login, refresh,
logout and a small synthetic upload from Vercel. The Vercel API is publicly
reachable and still relies on application authentication, quotas and rate limits.
The shared header only authenticates the Vercel proxy to Nginx. Use the Vercel
site for login. The direct Codespaces UI cannot access the API in protected mode.
Sleeping Codespaces interrupt API service. If the Codespace name changes, update
the fixed destination in frontend/vercel.json before deploying again.

On failure, make port 8080 private first. Restore compose.cloud.yaml from the
printed backup directory and restore the prior gateway.env if it existed.
Recreate the frontend with the original Compose options. No database downgrade
is needed for this gateway change. If an older frontend image is used, keep
the port private because that image does not check the shared header.
