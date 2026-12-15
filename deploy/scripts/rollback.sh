#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"; lock
[[ ${2:-} == --schema-compatible ]] || die 'Administrator must confirm schema compatibility with --schema-compatible'
REL=$(realpath "${1:?release directory}"); [[ $REL == "$ROOT/releases/"* && -f $REL/image-tags.env ]] || die 'Invalid release'
cmp -s "$REL/docker-compose.prod.yml" "$ROOT/compose/docker-compose.prod.yml" || die 'Configuration differs; manual review required'
export TAGS="$REL/image-tags.env"; compose config --quiet; compose pull backend frontend worker beat
compose stop frontend backend worker beat
compose run --rm --no-deps backend python manage.py migrate --check
compose run --rm --no-deps backend python manage.py collectstatic --noinput
compose up -d --wait --wait-timeout 240 backend frontend worker beat
bash "$ROOT/scripts/health-check.sh"
cp "$TAGS" "$ROOT/compose/image-tags.env.tmp"; mv "$ROOT/compose/image-tags.env.tmp" "$ROOT/compose/image-tags.env"
rm -f "$ROOT/compose/candidate.env"; log 'Application rollback successful; database unchanged'
