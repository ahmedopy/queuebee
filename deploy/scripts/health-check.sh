#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"
compose exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"
compose exec -T redis redis-cli ping | grep -qx PONG
compose exec -T worker sh -c 'celery -A backend inspect ping -d "worker@$HOSTNAME" --timeout=5'
[[ $(docker inspect -f '{{.State.Running}}' "$(compose ps -q beat)") == true ]] || die 'Beat not running'
curl --fail --silent --show-error --max-time 15 -H "Host: $DOMAIN" -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8032/health/" | grep -q '"ok"'
curl -fsS --max-time 15 http://127.0.0.1:3032/ >/dev/null
curl -fsS --max-time 20 "https://$DOMAIN/health/" | grep -q '"ok"'
curl -fsS --max-time 20 "https://$DOMAIN/api/v1/auth/csrf/" >/dev/null
curl -fsS --max-time 20 "https://$DOMAIN/" >/dev/null
