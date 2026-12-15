#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
SRC=$(cd "$(dirname "$0")/.." && pwd)
load_config "$SRC/config/project.env"
[[ $EUID == 0 ]] || die 'Run as administrator with sudo'
USER_NAME=${1:?deployment username required}; id "$USER_NAME" >/dev/null; [[ $USER_NAME != root ]] || die 'Use dedicated user'
bash "$SRC/scripts/preflight.sh" "$SRC/config/project.env"
install -d -m 750 -o "$USER_NAME" "$ROOT"
for d in config compose env scripts backups logs releases incoming; do install -d -m 700 -o "$USER_NAME" "$ROOT/$d"; done
for f in config/project.env compose/docker-compose.prod.yml; do [[ -e $ROOT/$f ]] || install -m 600 -o "$USER_NAME" "$SRC/$f" "$ROOT/$f"; done
for f in "$SRC"/scripts/*.sh; do [[ -e $ROOT/scripts/${f##*/} ]] || install -m 700 -o "$USER_NAME" "$f" "$ROOT/scripts/"; done
if [[ ! -e $ROOT/env/postgres.env ]]; then sed "s/GENERATE/$(openssl rand -hex 32)/" "$SRC/env/postgres.env.example" > "$ROOT/env/postgres.env"; fi
if [[ ! -e $ROOT/env/backend.env ]]; then sed -e "s/^SECRET_KEY=GENERATE$/SECRET_KEY=$(openssl rand -hex 48)/" -e "s/^QUEUEBEE_IDENTITY_KEY=GENERATE$/QUEUEBEE_IDENTITY_KEY=$(openssl rand -hex 32)/" "$SRC/env/backend.env.example" > "$ROOT/env/backend.env"; fi
chown "$USER_NAME" "$ROOT/env/"*.env; chmod 600 "$ROOT/env/"*.env
SITE=/etc/nginx/sites-available/queuebee.conf; LINK=/etc/nginx/sites-enabled/queuebee.conf
if [[ ! -e $SITE && ! -e $LINK && ! -L $LINK ]]; then
  install -m 644 "$SRC/nginx/queuebee.conf" "$SITE"; ln -s "$SITE" "$LINK"
  if ! nginx -t; then rm -f "$LINK" "$SITE"; die 'Nginx configuration rejected'; fi
  systemctl reload nginx
else log 'Existing site preserved; administrator must review it'; fi
log 'Bootstrap finished; configure DNS/TLS, registry login and backups before deployment.'
