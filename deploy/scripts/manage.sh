#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"
[[ ! -f $ROOT/compose/candidate.env ]] || export TAGS="$ROOT/compose/candidate.env"
case ${1:-} in
 status) compose ps -a;; logs) compose logs --tail=100 "${2:-backend}";; health) bash "$ROOT/scripts/health-check.sh";; backup) bash "$ROOT/scripts/backup.sh";; restore-test) bash "$ROOT/scripts/restore-test.sh" "${2:?backup}";; rollback) bash "$ROOT/scripts/rollback.sh" "${2:?release}" "${3:-}";; restart) lock; [[ ${2:-} =~ ^(backend|frontend|worker|beat)$ ]] || die 'Specify app service'; compose restart "$2";; releases) ls -1 "$ROOT/releases";; disk) df -h "$ROOT"; du -sh "$ROOT/backups";; *) die 'status|logs|health|backup|restore-test|rollback|restart|releases|disk';; esac
