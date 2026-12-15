#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "${1:-$(dirname "$0")/../config/project.env}"
for cmd in docker nginx certbot ss flock curl openssl getent; do command -v "$cmd" >/dev/null || die "Install $cmd through administrator"; done
uname -a; df -h /opt; free -h; nproc; id; docker info >/dev/null; docker compose version; docker compose ls
for port in 3032 8032; do
  if ss -H -ltn "sport = :$port" | grep -q .; then
    svc=frontend; [[ $port == 8032 ]] && svc=backend
    ids=$(docker ps -q --filter label=com.docker.compose.project=queuebee --filter label=com.docker.compose.service="$svc")
    [[ -n $ids ]] || die "Port $port occupied by unrelated listener"
    docker port "$ids" | grep -q "127.0.0.1:$port$" || die "Port $port ownership uncertain"
  fi
done
getent ahosts "$DOMAIN" || log 'DNS not yet resolved'; ls -ld /opt "$ROOT" 2>/dev/null || true
log 'Review disk/memory, SSH identity and nginx -T with administrator before bootstrap.'
