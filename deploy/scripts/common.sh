#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
ROOT=/opt/queuebee
CONF="$ROOT/config/project.env"
die(){ echo "ERROR: $*" >&2; exit 1; }
log(){ echo "[$(date -u +%FT%TZ)] $*"; }
load_config(){
  local k v
  while IFS='=' read -r k v; do
    [[ -z $k || $k == \#* ]] && continue
    [[ $k =~ ^(PROJECT_NAME|DEPLOY_ROOT|DOMAIN|COMPOSE_PROJECT_NAME|BACKEND_HOST_PORT|FRONTEND_HOST_PORT|BACKEND_CONTAINER_PORT|FRONTEND_CONTAINER_PORT|POSTGRES_DB|POSTGRES_USER|POSTGRES_HOST|POSTGRES_PORT|BACKUP_RETENTION_DAYS|HEALTH_PATH|RELEASE_RETENTION)$ && $v =~ ^[a-zA-Z0-9./_-]+$ ]] || die 'Invalid configuration'
    export "$k=$v"
  done < "$1"
  [[ $PROJECT_NAME == queuebee && $DEPLOY_ROOT == "$ROOT" && $COMPOSE_PROJECT_NAME == queuebee && $DOMAIN == queuebee.getlogicgate.com && $BACKEND_HOST_PORT == 8032 && $FRONTEND_HOST_PORT == 3032 && $BACKEND_CONTAINER_PORT == 8000 && $FRONTEND_CONTAINER_PORT == 3000 && $BACKUP_RETENTION_DAYS =~ ^[1-9][0-9]*$ && $RELEASE_RETENTION =~ ^[1-9][0-9]*$ ]] || die 'Project allocation mismatch'
}
compose(){ docker compose -p queuebee --env-file "$CONF" --env-file "${TAGS:-$ROOT/compose/image-tags.env}" -f "${COMPOSE_FILE_QB:-$ROOT/compose/docker-compose.prod.yml}" "$@"; }
lock(){ exec 9>"$ROOT/deploy.lock"; flock -n 9 || die 'Another project operation is running'; }
