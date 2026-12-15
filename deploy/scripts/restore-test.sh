#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"; lock
D=$(realpath "${1:?backup directory}"); [[ $D == "$ROOT/backups/"* ]] || die 'Invalid backup path'
(cd "$D"; sha256sum -c SHA256SUMS); tar -tzf "$D/media.tar.gz" >/dev/null
DB="qb_restore_$(openssl rand -hex 8)"
compose exec -T postgres createdb -U "$POSTGRES_USER" "$DB"
trap 'compose exec -T postgres dropdb -U "$POSTGRES_USER" "$DB"' EXIT
compose exec -T postgres pg_restore --exit-on-error -U "$POSTGRES_USER" -d "$DB" < "$D/database.dump"
compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$DB" -c 'SELECT count(*) FROM django_migrations;'
