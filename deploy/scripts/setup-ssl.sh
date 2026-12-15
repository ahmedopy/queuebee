#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
load_config "$CONF"
[[ $EUID == 0 ]] || die 'Administrator required'
IP=${1:?approved VPS public IPv4 required}; EMAIL=${2:?certificate email required}
getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u | grep -Fxq "$IP" || die 'DNS does not match approved IPv4'
nginx -t
certbot --nginx -d "$DOMAIN" --redirect --non-interactive --agree-tos -m "$EMAIL"
nginx -t && systemctl reload nginx
certbot renew --dry-run
