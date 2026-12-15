# QueueBee production runbook

Status: draft infrastructure, statically checked only. Do not enable production until the full local container rehearsal and administrator review pass. No live changes were made. Commands assume Ubuntu/Debian host, Bash and modern Docker Compose v2 with `--wait`. Use the approved domain and an x86-64 VPS (workflow builds amd64 by default). Stop if any phase fails.

## Phase 1: Understand the project architecture
Local: read `docs/ARCHITECTURE.md`. QueueBee uses Django, Next.js, PostgreSQL, Redis, worker and Beat. Confirm no other project uses 3032/8032. No administrator needed locally.

## Phase 2: Verify production application configuration
Local: review `docs/ENVIRONMENT_VARIABLES.md` and existing Dockerfiles. Apply the supplied backend URL file, which adds dependency readiness. Keep existing Dockerfiles. Merge `gitignore.additions` and `gitattributes.additions` into root files, not overwrite. Remove old MarketNest deployment files from this repository after checking they are only references. Do not delete any live configuration. Confirm test suites and branch strategy with repository owner.

## Phase 3: Build and test Docker images
Git Bash/WSL at repository root:
```bash
docker build -t queuebee/backend:ci backend
docker build -t queuebee/frontend:ci frontend
```
Docker access required. Both builds must exit zero. Do not use real production env. Inspect image users with `docker image inspect --format '{{.Config.User}}' queuebee/backend:ci queuebee/frontend:ci`.

## Phase 4: Prepare local deployment infrastructure
Merge this package into the actual repository. `deploy/config/project.env` fixes the allocation. Nginx is host-side; volumes are Compose-managed; no runtime frontend secrets. Do not commit real env files. Review every diff before commit.

## Phase 5: Validate local infrastructure
Use disposable Docker engine, never the shared VPS. Git Bash/WSL:
```bash
for f in deploy/scripts/*.sh; do bash -n "$f" || break; done
cp deploy/env/backend.env.example deploy/env/backend.env
cp deploy/env/postgres.env.example deploy/env/postgres.env
sed -i "s/GENERATE/$(openssl rand -hex 40)/g" deploy/env/backend.env deploy/env/postgres.env
printf 'BACKEND_IMAGE=queuebee/backend:ci\nFRONTEND_IMAGE=queuebee/frontend:ci\n' > deploy/compose/image-tags.env
qb(){ docker compose --env-file deploy/config/project.env --env-file deploy/compose/image-tags.env -f deploy/compose/docker-compose.prod.yml "$@"; }
qb config --quiet
qb up -d --wait postgres redis
qb run --rm backend python manage.py check --deploy
qb run --rm backend python manage.py makemigrations --check --dry-run
qb run --rm backend python manage.py test
qb run --rm backend python manage.py migrate --noinput
qb run --rm backend python manage.py seed_plans
qb run --rm backend python manage.py collectstatic --noinput
qb up -d --wait
curl -fsS -H 'X-Forwarded-Proto: https' http://127.0.0.1:8032/health/
curl -fsS http://127.0.0.1:3032/
qb ps
qb down
```
Only run on isolated local engine; `down` retains local data. Run real frontend tests after recovering missing suite. Verify tenant isolation, queue concurrency, CSRF, avatar access and Celery scheduled tasks with disposable accounts. Remove only temporary local env files after testing. Production readiness remains blocked if tests are absent or fail. See VALIDATION.md.

## Phase 6: Create the production subdomain
DNS provider dashboard: A record `queuebee` → approved VPS IPv4. Both project domains can share one IP because Nginx selects server_name. Verify `nslookup queuebee.getlogicgate.com` or `dig +short queuebee.getlogicgate.com A`. Review AAAA records and proxy status; remove/change only with owner approval. For this SSL script use direct DNS rather than a proxied A record. Confirm parent domain before proceeding.

## Phase 7: Prepare Docker Hub repositories
Create private `queuebee-backend` and `queuebee-frontend` in approved namespace. Create CI push PAT and distinct VPS pull-only PAT. Keep tags corresponding to retained releases and backups; do not delete active digests. No application credentials in registry or frontend build.

## Phase 8: Transfer infrastructure configuration to the VPS
PowerShell or Git Bash (replace placeholders):
```bash
ssh -p SSH_PORT -i PATH_TO_KEY DEPLOY_USER@VPS_HOST
```
Obtain host-key fingerprint from administrator out of band and verify before accepting. In VPS shell create `mkdir -p ~/queuebee-staging`. Exit VPS. From repository root in PowerShell or Git Bash:
```bash
scp -P SSH_PORT -i PATH_TO_KEY -r deploy DEPLOY_USER@VPS_HOST:~/queuebee-staging/
```
Do not transfer source, local env, database or media. Clean local generated env files from deploy/ before SCP; only templates should be sent.

## Phase 9: Execute the VPS bootstrap process
VPS as deployment user:
```bash
cd ~/queuebee-staging/deploy
bash scripts/preflight.sh
```
Administrator checks `sudo nginx -T`, host capacity, existing sites and ports, and approved SSH access; install missing tools through standard OS packages after reviewing existing server (Docker Engine/Compose plugin, Nginx, Certbot Nginx plugin, curl, openssl, util-linux, iproute2). Do not install a second Nginx. If conflict stop. Then authorized admin:
```bash
sudo bash scripts/bootstrap-vps.sh DEPLOY_USER
```
Verify `/opt/queuebee` ownership and env permissions (`stat -c '%a %U %n' /opt/queuebee/env/*.env`). Docker access is root-equivalent; do not give CI unrestricted sudo. Existing files are preserved. Bootstrap assumes sites-available/sites-enabled layout; otherwise admin must adapt.

## Phase 10: Configure production environment variables
VPS deployment user: edit `/opt/queuebee/env/backend.env` with a secure terminal editor. Default integrations disabled, secrets generated once. PostgreSQL credentials are shared through postgres.env. Do not cat secrets into support logs. `docker login -u NAMESPACE` and paste pull-only PAT interactively; protect Docker credential configuration. Confirm external integrations separately.

## Phase 11: Configure Nginx and SSL
Administrator on VPS, only after direct DNS matches approved public IP and port 80 works:
```bash
sudo nginx -t
sudo /opt/queuebee/scripts/setup-ssl.sh VPS_PUBLIC_IPV4 ADMIN_EMAIL
```
Certbot modifies only matching site and enables redirect. `sudo certbot renew --dry-run` tests renewal (all managed certificates; coordinate with admin). Verify certificate and redirects. A 502 before application starts is expected; invalid TLS is not. Raw media denied intentionally; authenticated API serves avatars.

## Phase 12: Configure GitHub Actions CI/CD
Workflow runs validation on production pushes and manual runs. Builds both images by design; no selective skips. Release gated by repository variable PRODUCTION_READY=true and production environment. Use approved branch protection and required reviews. See docs/CI_CD_SETUP.md. Infra changes require administrator installing reviewed updated scripts/config prior to next release; routine app deployments cannot modify host Nginx.

## Phase 13: Configure GitHub secrets and variables
GitHub Settings → Secrets and variables → Actions; Settings → Environments → production. Follow exact names in CI_CD_SETUP.md. Set PRODUCTION_READY=false initially. Keep database secrets only on VPS. Verify host-key line independently (nonstandard port uses `[host]:port`).

## Phase 14: Perform the first production deployment
Local Git Bash: `git status`, review `git diff`, stage intended files, `git commit -m 'Prepare QueueBee production infrastructure'`. Push approved production branch only after approval. Run workflow with gate false; verify tests. After all preflight checks, registry login and TLS, set gate true and manually run workflow on production. Confirm both images appear in private registry, then deployment logs show migration, seed, static collection and health checks. Do not retry a failed migration blindly.

## Phase 15: Verify the production application
VPS deployment user:
```bash
/opt/queuebee/scripts/manage.sh status
/opt/queuebee/scripts/manage.sh health
/opt/queuebee/scripts/manage.sh releases
/opt/queuebee/scripts/manage.sh backup
```
Browser: verify login, business creation, plan list, queue joining/tracking, staff counter operations, private avatar upload, and no-show schedule. Verify HTTPS and cookies, and restore-test a backup using its reported directory. Confirm no DB/Redis host ports. Check Nginx and app logs without disclosing personal data.

## Phase 16: Understand future deployments, backup and rollback
Each deployment rebuilds both images and records digests. Maintenance downtime is intentional for consistent pre-migration backups; no zero-downtime guarantee. Use administrator-approved daily backup schedule (deployment user's `crontab -e`):
```
15 2 * * * /opt/queuebee/scripts/backup.sh >> /opt/queuebee/logs/backup.log 2>&1
```
Add project-specific log rotation via administrator; monitor failed cron runs. Daily live backups are not atomic across media and database; use maintenance backup for consistent recovery. Encrypt and copy offsite with approved storage/keys; no provider supplied. Store application and identity keys securely separately. Retention: 14 days local, 10 successful releases. Restore test: `manage.sh restore-test /opt/queuebee/backups/BACKUP_NAME` (use full script path). Rollback only after schema review: `manage.sh rollback /opt/queuebee/releases/RELEASE_NAME --schema-compatible`. No automatic schema reversal. See troubleshooting.
