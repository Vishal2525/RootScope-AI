#!/bin/sh
# Execute inside the built nginx image only, with --network none.
set -eu
test -x /docker-entrypoint.d/40-rootscope-origin.sh
cat > /etc/nginx/conf.d/mock.conf <<'NGINX'
server {
    listen 127.0.0.1:8000;
    location = /health {
        if ($http_x_origin_secret != "") { return 500; }
        return 200 "ok";
    }
    location = /protected {
        if ($http_authorization != "Bearer synthetic") { return 401; }
        if ($http_cookie != "demo=test") { return 401; }
        add_header Set-Cookie "example=test; HttpOnly; Secure; SameSite=Strict";
        return 200 "ok";
    }
}
NGINX
unset ORIGIN_SECRET ROOTSCOPE_LOCAL_DIRECT_API
configure=/docker-entrypoint.d/40-rootscope-origin.sh
check() {
    "$configure"
    nginx
    wget -qO- http://127.0.0.1/dashboard | grep -q 'id="root"'
    if [ "$1" = local ]; then
        test "$(wget -qO- http://127.0.0.1/api/health)" = ok
    else
        wget -S -O /dev/null http://127.0.0.1/api/health 2>&1 | grep -q '403 Forbidden'
        wget -S -O /dev/null --header 'X-Origin-Secret: wrong' http://127.0.0.1/api/health 2>&1 | grep -q '403 Forbidden'
    fi
    if [ "$1" = protected ]; then
        test "$(wget -qO- --header "X-Origin-Secret: $ORIGIN_SECRET" http://127.0.0.1/api/health)" = ok
        wget -S -O /dev/null --header "X-Origin-Secret: $ORIGIN_SECRET" --header 'Authorization: Bearer synthetic' --header 'Cookie: demo=test' http://127.0.0.1/api/protected 2>&1 | grep -qi 'Set-Cookie: example=test'
    fi
    nginx -s quit
    sleep 1
    echo "$1 passed"
}
check missing
export ROOTSCOPE_LOCAL_DIRECT_API=1
check local
export ORIGIN_SECRET=invalid
if "$configure"; then exit 1; fi
export ORIGIN_SECRET="$(printf '%064d' 1)"
check protected
