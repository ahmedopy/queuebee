# CI/CD setup
GitHub Settings > Environments > New environment `production`; limit deployment branch to production and add required reviewers where supported. Settings > Secrets and variables > Actions: set repository variables (gate must be repository-level), secrets may be production-environment scoped.

| Name | Type | Value |
|---|---|---|
| DOCKER_HUB_PAT | secret | CI push token |
| VPS_SSH_KEY | secret | dedicated private SSH key, multiline |
| DOCKER_HUB_USERNAME | variable | registry namespace |
| VPS_HOST | variable | approved hostname or IPv4 |
| VPS_PORT | variable | SSH port, numeric |
| VPS_USER | variable | dedicated deploy user |
| VPS_KNOWN_HOSTS | variable | independently verified complete known_hosts line(s) |
| PROJECT_DOMAIN | variable | queuebee.getlogicgate.com |
| PRODUCTION_READY | repository variable | false until all gates passed, then true |

VPS pull PAT stored only on VPS via docker login. Private SSH key never committed. Obtain host public key/fingerprint via administrator; do not trust ssh-keyscan alone. Workflow validates branch, runs migration checks, backend tests, frontend build and tests if present, Bash and Compose validation, then builds/pushes both commit-tagged images and uploads config. Release records pulled digests. Configure Docker Hub immutable tag policy if available. Actions currently pinned to major tags, not commit hashes; review and pin trusted SHAs before enabling. Image check verifies non-root user only; run approved vulnerability scan separately before enabling (not a complete security scan). GitHub runner architecture amd64; verify VPS matches. CI does not install host packages or perform sudo. Config/script changes are staged and rejected until administrator reviews and installs them. Nginx changes are manual and must preserve TLS modifications. Do not enable until missing tests restored and full container rehearsal passed.
