#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"
[[ ${QB_LOCK_HELD:-} == 1 ]] || lock
D=$(mktemp -d "$ROOT/backups/.partial.XXXXXX"); trap 'rm -rf -- "$D"' EXIT
compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$D/database.dump"
compose exec -T postgres pg_restore -l < "$D/database.dump" >/dev/null
compose run --rm --no-deps -T --entrypoint tar backend -C /app/media -czf - . > "$D/media.tar.gz"
tar -tzf "$D/media.tar.gz" >/dev/null
cp "${TAGS:-$ROOT/compose/image-tags.env}" "$D/images.env"
(cd "$D"; sha256sum database.dump media.tar.gz images.env > SHA256SUMS)
DEST="$ROOT/backups/$(date -u +%Y%m%dT%H%M%S)-${D##*.}"; mv "$D" "$DEST"; trap - EXIT
find "$ROOT/backups" -mindepth 1 -maxdepth 1 -type d -name '20*T*' -mtime +"$BACKUP_RETENTION_DAYS" -exec rm -rf -- {} +
log "Backup: $DEST"
