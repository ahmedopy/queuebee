#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"; lock
SHA=${1:?commit SHA}; NS=${2:?registry namespace}; [[ $SHA =~ ^[a-f0-9]{40}$ && $NS =~ ^[a-z0-9][a-z0-9_-]*$ ]] || die 'Invalid release input'
STAGE="$ROOT/incoming/$SHA"; [[ ! -f $ROOT/compose/candidate.env ]] || die 'Unresolved candidate release; administrator recovery required'
[[ -f $STAGE/compose/docker-compose.prod.yml ]] || die 'Missing staged compose'
# Use installed trusted scripts; infra changes are reviewed by administrator.
cmp -s "$STAGE/compose/docker-compose.prod.yml" "$ROOT/compose/docker-compose.prod.yml" || die 'Compose changed: administrator review/install required'
cmp -s "$STAGE/config/project.env" "$CONF" || die 'Project config changed: administrator review required'
for f in "$STAGE"/scripts/*.sh; do cmp -s "$f" "$ROOT/scripts/${f##*/}" || die 'Script changed: administrator review required'; done
for f in "$ROOT/env/backend.env" "$ROOT/env/postgres.env"; do [[ -s $f ]] || die 'Missing runtime env'; grep -q GENERATE "$f" && die 'Uninitialized secret'; done
LIVE="$ROOT/compose/image-tags.env"
# A copied local image-tags file is not a successful release. Match retained release metadata.
FIRST_RELEASE=1
if [[ -f $LIVE ]]; then
  for record in "$ROOT"/releases/*/image-tags.env; do
    if [[ -f $record ]] && cmp -s "$record" "$LIVE"; then FIRST_RELEASE=0; break; fi
  done
fi
if (( FIRST_RELEASE )); then
  [[ -z $(docker ps -aq --filter label=com.docker.compose.project=queuebee) ]] || die 'Existing QueueBee containers without a recorded release; review before deploying'
  [[ -z $(docker volume ls -q --filter label=com.docker.compose.project=queuebee) ]] || die 'Existing QueueBee volumes without a recorded release; review data and credentials before deploying'
  if docker volume inspect queuebee_postgres_data >/dev/null 2>&1; then die 'Existing PostgreSQL volume; review before first deployment'; fi
fi
NEW=$(mktemp "$ROOT/compose/.tags.XXXXXX")
trap 'rm -f "$NEW"' EXIT
printf 'BACKEND_IMAGE=%s/queuebee-backend:%s\nFRONTEND_IMAGE=%s/queuebee-frontend:%s\n' "$NS" "$SHA" "$NS" "$SHA" > "$NEW"
export TAGS="$NEW"; compose config --quiet; compose pull
# Record pulled immutable digests for release and use them for startup.
for svc in backend frontend; do
  ref="$NS/queuebee-$svc:$SHA"; digest=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$ref" | grep -m1 "queuebee-$svc@sha256:")
  sed -i "s|^${svc^^}_IMAGE=.*|${svc^^}_IMAGE=$digest|" "$NEW"
done
cp "$NEW" "$ROOT/compose/candidate.env"
trap 'rc=$?; if ((rc)); then log "Release failed; inspect logs and migration compatibility before rollback. Do not automatically reverse migrations."; fi; rm -f "$NEW"' EXIT
compose up -d --wait --wait-timeout 150 postgres redis
# Maintenance window: stop writers before backup and migrations.
if (( ! FIRST_RELEASE )); then
  compose stop frontend backend worker beat
  TAGS="$LIVE" QB_LOCK_HELD=1 bash "$ROOT/scripts/backup.sh"
fi
compose run --rm --no-deps backend python manage.py migrate --noinput
compose run --rm --no-deps backend python manage.py migrate --check
if (( FIRST_RELEASE )); then compose run --rm --no-deps backend python manage.py seed_plans; fi
compose run --rm --no-deps backend python manage.py collectstatic --noinput
# Persist candidate references for diagnostics even if startup fails.
cp "$NEW" "$ROOT/compose/candidate.env"
compose up -d --wait --wait-timeout 240 backend frontend worker beat
bash "$ROOT/scripts/health-check.sh"
REL="$ROOT/releases/$(date -u +%Y%m%dT%H%M%S)-$SHA"; mkdir "$REL"; cp "$NEW" "$REL/image-tags.env"; cp "$ROOT/compose/docker-compose.prod.yml" "$REL/"; cp "$CONF" "$REL/"
cp "$NEW" "$LIVE.tmp"; mv "$LIVE.tmp" "$LIVE"; rm -f "$ROOT/compose/candidate.env"
find "$ROOT/releases" -mindepth 1 -maxdepth 1 -type d -name '20*T*' | sort -r | tail -n +$((RELEASE_RETENTION+1)) | while IFS= read -r p; do rm -rf -- "$p"; done
trap 'rm -f "$NEW"' EXIT; log "Release successful: $REL"
