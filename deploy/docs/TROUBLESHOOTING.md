# Troubleshooting
Run VPS commands as deploy user from /opt/queuebee. `scripts/manage.sh status`, `scripts/manage.sh logs SERVICE`, `scripts/manage.sh health` are scoped. First failure: stop and inspect. Do not prune, delete volumes, disable TLS/CSRF, or restart unrelated services.

| Symptom | Diagnostic and resolution |
|---|---|
| Build or dependencies | CI log; `npm ci`, `pip install -r requirements.txt` in disposable environment; fix lock/dependency errors, do not bypass tests. |
| Registry pull denied | `docker login` with correct namespace and pull token; confirm commit tag in private registry. Never echo token. |
| SSH failure | Verify SSH port, key permissions and independently confirmed host key. Never disable strict checking. |
| Port conflict | `ss -ltn` and project container labels; admin resolves conflict without changing allocated ports. |
| Startup / health failure | status, logs backend/frontend/worker/beat; candidate.env retained for diagnostics; DB and Redis health must pass. |
| DB connection | logs postgres/backend; compare env variable names and postgres service name privately; no public DB ports. Existing DB password cannot be changed merely by changing env. |
| Migration failure | Review trace, pre-migration backup and schema; maintain downtime; no automatic reverse. |
| Nginx 502/504 | admin `nginx -t`, check upstream port and service health, review site error log; resolve app issue before timeout tuning. |
| CSRF / CORS / cookies | Verify same HTTPS origin, trusted origin, forwarded proto, cookie flags; browser API requests use /api/v1. Do not loosen security. |
| Redirect loop | Nginx must overwrite X-Forwarded-Proto with scheme, HTTPS termination correctly configured. |
| Incorrect API | Check frontend build arg and direct /api/v1 proxy; rebuild image if needed. |
| DNS / SSL | `dig` A/AAAA, `curl -Iv https://queuebee.getlogicgate.com`, admin certbot logs; direct DNS required by setup script. |
| Static / avatar | Verify collectstatic succeeded and static volume; avatars through /api/v1/auth/avatar/, raw media deliberately denied. |
| Worker / scheduler | logs worker/beat, inspect ping, verify a disposable scheduled ticket expires; only one Beat. |
| Disk | `scripts/manage.sh disk`; review scoped backups/releases, coordinate image retention with admin; no global prune. |
| CI/CD failure | Check gate, environment approval, tests, staged config match, architecture and SSH. Review candidate before retry. |
| Rollback | Select known release, review migration compatibility and config, explicitly pass --schema-compatible. Database recovery separate, destructive recovery requires administrator approval. |

Failed first deployment: no prior image to roll back. Preserve database, candidate refs and logs. Administrator must diagnose and either complete compatible release or recover from known backup. After reviewing candidate state, archive candidate.env before a deliberate retry; never delete DB to clear error. A failed later deployment may leave new schema in place even if old images still exist. Restore-test uses temporary DB on same PostgreSQL service, so schedule during low load and confirm capacity. Do not restore over live data.
