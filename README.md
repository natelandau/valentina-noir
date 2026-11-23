[![Changelog](https://img.shields.io/github/v/release/natelandau/valentina-noir?include_prereleases&label=changelog)](https://github.com/natelandau/valentina-noir/releases) [![Tests](https://github.com/natelandau/valentina-noir/actions/workflows/automated-tests.yml/badge.svg)](https://github.com/natelandau/valentina-noir/actions/workflows/automated-tests.yml) [![codecov](https://codecov.io/gh/natelandau/valentina-noir/graph/badge.svg?token=jxh4KfYKk7)](https://codecov.io/gh/natelandau/valentina-noir)

# Valentina Noir

Valentina Noir is a comprehensive API for managing World of Darkness tabletop role-playing games. Developer documentation is available at [docs.valentina-noir.com](https://docs.valentina-noir.com).

## Technologies

Valentina is built using the following core technologies:

- [Litestar](https://litestar.dev/) - Lightweight and flexible Python ASGI framework
- [PostgreSQL](https://www.postgresql.org/) - Relational database
- [Tortoise ORM](https://tortoise.github.io/) - Async Python ORM
- [Redis](https://redis.io/) - In-memory data structure store
- [Granian](https://github.com/emmett-framework/granian) - ASGI server for Python

## Local development

To run the API on your computer with its own database, Redis, and storage, and to run the tests, read [CONTRIBUTING.md](CONTRIBUTING.md). One command, `uv run duty up`, starts a complete local stack with test data. No credentials or settings file are necessary.

The rest of this README covers how to deploy and operate Valentina Noir as a service: deploys, the Docker image, database backups, and request logging.

## Deploying

Production runs on [Railway](https://railway.com/). Railway builds and deploys the `production` branch with settings kept in the Railway service: a build of the `Dockerfile`, the pre-deploy command `app migrate`, a healthcheck on `/healthz`, and a restart when the container fails. A push to `main` does not deploy.

A version tag deploys production:

1. Push a tag `vX.Y.Z` whose version matches the version in `pyproject.toml`. Only a final version deploys. A prerelease tag, such as `v1.2.0rc1`, does not start the workflow.
2. The `Create Release` workflow (`.github/workflows/create-release.yml`) runs the tests, creates the GitHub release, and publishes the image to GHCR. Then it moves the `production` branch to the tagged commit. It never moves `production` to an older version.
3. Railway builds the commit and runs `app migrate`. If the pre-deploy command or the healthcheck fails, the deploy stops and the running container continues to serve.

For a new deployment with an empty database, read [Creating the first global admin](#creating-the-first-global-admin) before the first start.

To deploy an earlier version, run the `Rollback Production` workflow (`.github/workflows/rollback.yml`) with an existing `vX.Y.Z` tag. It moves `production` to that tag and skips the tests, the release, and the image. A rollback does not reverse database migrations.

## Running with Docker

The Docker image is available at `ghcr.io/natelandau/valentina-noir`. Each release publishes the version tags, and a tag push also moves `latest`. The container requires PostgreSQL and Redis. The image is the last stage of the `Dockerfile`. The `compose.yml` in the repository builds the `dev` stage for local development and is not an example of a deployment.

### Docker-Specific Environment Variables

The container entrypoint reads these variables. They are also in `.env.example`. The local development stacks do not use them.

| Variable              | Default | Description                                                                                                                                                                           |
| --------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PUID`                | `1000`  | UID for the application user inside the container                                                                                                                                     |
| `PGID`                | `1000`  | GID for the application user inside the container                                                                                                                                     |
| `VAPI_DOCKER_MIGRATE` | `false` | Set to `true` to run database migrations and seed reference data on startup                                                                                                           |
| `VAPI_DOCKER_SEED`    | `false` | Set to `true` to seed reference data on startup without migrating. Has no effect when `VAPI_DOCKER_MIGRATE` is `true`, which already seeds                                            |
| `VAPI_DOCKER_RESTORE` | `false` | Set to `true` to restore the database from the most recent S3 backup on startup. Don't forget to set `VAPI_DOCKER_MIGRATE=true` to bring the schema up to date with the current code. |

`app migrate` applies pending migrations and then seeds the reference data. Some migrations add reference-data columns that only the seed fills in, so the two always run together. The seed is idempotent and runs in one transaction, so a failed seed leaves the reference data unchanged and `app migrate` exits with an error. `app seed` still exists to re-seed without migrating.

Each seed records a fingerprint of the fixture files and migrations it ran against. At startup the server compares that fingerprint with its own build and logs an error when they differ, for example after deploying new code without running `app migrate`. The server still starts, but reference fields such as trait trackers can be missing until `app migrate` runs.

When several replicas share one database, run migrate and seed once per deploy rather than in every container. A pre-deploy command such as `app migrate` does this, with `VAPI_DOCKER_MIGRATE` and `VAPI_DOCKER_SEED` left `false`. A failed pre-deploy command stops the deploy, and restarts never re-run it.

Set `PUID` and `PGID` to match the host user's UID/GID when using bind-mounted volumes to avoid permission issues. Find your UID and GID with:

```bash
id -u  # UID
id -g  # GID
```

All application configuration variables from `.env.example` are also supported and should be passed to the container via an env file or environment variables.

`VAPI_DEBUG` is the only switch for debug mode. The server sets `LITESTAR_DEBUG` from it at startup, so setting `LITESTAR_DEBUG` yourself has no effect.

### Behind a reverse proxy

The API reads the real client address from one header, named by `VAPI_SERVER__CLIENT_IP_HEADER` (default `X-Real-IP`). Rate limiting for requests without an API key, the failed-authentication throttle, and request logs all use that address.

The API reads the header only when the connecting peer is in `VAPI_SERVER__TRUSTED_PROXIES`. A request from any other peer keeps its socket address, whatever headers it sends. Set the variable to a comma-separated list of networks in CIDR notation. Give each network by its network address, such as `10.0.0.0/8` and not `10.1.2.3/8`, or the API does not start. A bare address trusts that one host. An empty value trusts no peer.

The default trusts the private, CGNAT, and loopback ranges: `10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,127.0.0.0/8,fc00::/7,::1/128`. Railway's edge reaches the container over the project's private network and publishes no fixed address range, so the default covers all of these. The default also trusts other services on the same private network, so do not run untrusted workloads there. When you publish the container's port with Docker and no proxy sits in front, outside callers can arrive from the Docker bridge gateway (for example `172.17.0.1`), which the default trusts. In that case, set `VAPI_SERVER__TRUSTED_PROXIES` to an empty value.

Callers can send any header, so set `VAPI_SERVER__CLIENT_IP_HEADER` to a header your edge proxy overwrites: Railway's edge overwrites `X-Real-IP`, and Cloudflare sets `CF-Connecting-IP`. When a request carries the header more than once, the API uses the last line. In a comma-separated value it uses the rightmost entry. A proxy that appends adds its value in those positions, after the caller's. Set the header to an empty value when no proxy sits in front, so the connecting peer's address is used.

### Rate limits

Every request counts against two global token-bucket policies, kept per API key (or per client address when no key is sent):

| Policy   | Capacity | Refill rate         |
| -------- | -------- | ------------------- |
| `hourly` | 1000     | 0.28 tokens/second  |
| `burst`  | 60       | 1 token/second      |

To change them, define numbered `VAPI_RATE_LIMIT__POLICIES__<n>__*` blocks as shown in `.env.example`. Setting any policy variable replaces both defaults, so define every policy you want to keep, each with at least `NAME` and `REFILL_RATE`. Set `VAPI_RATE_LIMIT__POLICIES={}` to turn off the global limits. The per-route limits on key rotation, user registration, and asset uploads do not depend on these settings.

`VAPI_RATE_LIMIT__ALLOW_IGNORE_HEADER` lets requests skip rate limiting with the `X-Testing-Ignore-Rate-Limit` header. It defaults to `false`. Keep it `false` in production, because any caller can send that header. The test suite enables it.

### Asset CDN invalidation

Images are served through CloudFront with a one-year `immutable` cache header. To remove a deleted asset from the CDN, set `VAPI_AWS__CLOUDFRONT_DISTRIBUTION_ID` to the distribution's ID. The API then sends a CloudFront invalidation for each deleted asset. The daily purge of archived assets, which deletes assets archived longer than `VAPI_RETENTION__ARCHIVED_DAYS` (default 30), batches its paths into as few invalidations as it can, up to 3,000 paths each.

The IAM user behind `VAPI_AWS__ACCESS_KEY_ID` needs `cloudfront:CreateInvalidation` on `arn:aws:cloudfront::<account-id>:distribution/<distribution-id>`. If the setting is empty, the API skips invalidation and deleted files stay in edge caches until the cache lifetime ends. A failed invalidation is logged and does not fail the delete.

## Creating the first global admin

On a database with no active global admin, the API creates one at startup from a key that you supply. The API never prints the key.

1. Generate a key with `uv run duty generate_api_key`. On a machine without a checkout, run `openssl rand -hex 32`.
2. Store the key in your password manager or secret store.
3. Set `VAPI_BOOTSTRAP_ADMIN__USERNAME`, `VAPI_BOOTSTRAP_ADMIN__EMAIL`, and `VAPI_BOOTSTRAP_ADMIN__API_KEY`. For Docker or Kubernetes secrets, set `VAPI_BOOTSTRAP_ADMIN__API_KEY_FILE` to the path of the secret instead.
4. Start the API. The log shows one line with the ID, username, and email of the new admin.
5. Send a request with the key to a global admin endpoint to confirm that the key works, for example `curl -H "X-API-KEY: API_KEY" https://HOST/api/v1/admin/developers`.
6. Delete the `VAPI_BOOTSTRAP_ADMIN__*` variables.

The API reads these settings at startup in every environment, not only in the Docker image. They are also in `.env.example`.

| Variable                             | Description                                                                                                                                        |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `VAPI_BOOTSTRAP_ADMIN__USERNAME`     | Username of the first global admin                                                                                                                 |
| `VAPI_BOOTSTRAP_ADMIN__EMAIL`        | Email of the first global admin                                                                                                                    |
| `VAPI_BOOTSTRAP_ADMIN__API_KEY`      | API key of the first global admin, at least 32 printable characters with no whitespace. Set this or `VAPI_BOOTSTRAP_ADMIN__API_KEY_FILE`, not both |
| `VAPI_BOOTSTRAP_ADMIN__API_KEY_FILE` | Path to a file that holds the API key, for example a Docker or Kubernetes secret                                                                   |

When an active global admin exists, the `VAPI_BOOTSTRAP_ADMIN__*` settings have no effect and the API logs a warning. If the username or email already belongs to a developer, the API logs an error and creates no admin, so check the startup log when the line from step 4 is missing.

### Recovering a lost admin key

To replace a key that you lost, run `app developer new-key` inside the running container. The new key prints in your terminal, and the old key stops working at once.

```bash
docker exec -it <container> app developer new-key --username USERNAME
```

On Railway, open a shell in the `valentina-noir` service with `railway ssh`, then run `app developer new-key --username USERNAME`. Do not use `railway run`, because it runs on your computer and cannot reach the private database.

## Database Backups

Valentina Noir can automatically back up the PostgreSQL database to S3 on a daily schedule. Backups use `pg_dump` in custom format (`.dump`) and are stored under `db_backups/` in the configured S3 bucket. Point the CloudFront distribution's origin path at `VAPI_AWS__CLOUDFRONT_ORIGIN_PATH`, and grant CloudFront read access to that prefix only, so the CDN never serves `db_backups/`. The API refuses to start S3 work when the origin path is empty or falls under `db_backups/`.

Backups and assets share one bucket, and the code cannot see the CloudFront configuration. Keep these AWS settings correct by hand:

- The origin path of the CloudFront distribution must be the same as `VAPI_AWS__CLOUDFRONT_ORIGIN_PATH`.
- Add a bucket policy statement that denies `s3:GetObject` on `db_backups/*` to the CloudFront principal (the origin access control service principal or origin access identity). As an alternative, keep backups in a separate bucket that CloudFront cannot read.

**Requirements:**

- `pg_dump` must be available in the environment (included in the Docker image)
- AWS credentials and S3 bucket must be configured (the same `VAPI_AWS__*` variables used for asset storage)

**Enable backups** by setting `VAPI_BACKUP__ENABLED=true`. Backups are disabled by default.

| Variable                      | Default     | Description                                  |
| ----------------------------- | ----------- | -------------------------------------------- |
| `VAPI_BACKUP__ENABLED`        | `false`     | Enable automatic database backups            |
| `VAPI_BACKUP__CRON`           | `0 3 * * *` | Cron schedule (default: 3 AM daily)          |
| `VAPI_BACKUP__RETAIN_DAILY`   | `7`         | Number of daily backups to keep              |
| `VAPI_BACKUP__RETAIN_WEEKLY`  | `4`         | Weekly backups to keep (oldest per ISO week) |
| `VAPI_BACKUP__RETAIN_MONTHLY` | `6`         | Monthly backups to keep (oldest per month)   |
| `VAPI_BACKUP__RETAIN_YEARLY`  | `2`         | Yearly backups to keep (oldest per year)     |

**Retention policy:** Every backup is a daily backup. At prune time, the retention logic selects which backups to keep: the N most recent for daily, and the oldest backup from each week/month/year for the other tiers. A single backup can satisfy multiple tiers. Backups not covered by any tier are deleted.

### Restoring from a backup

The scheduled backup task (see `src/vapi/lib/scheduled_tasks.py`) uploads a
daily `pg_dump -Fc` file to S3 under `db_backups/`. The `app restore` command
replaces the current database with one of these backups.

```bash
# Restore the most recent S3 backup (default)
uv run app restore

# Restore a specific backup from S3
uv run app restore --s3-path db_backups/2026-04-15.dump

# Restore from a local .dump file
uv run app restore --file /path/to/backup.dump

# Skip the confirmation prompt (used by scripts / docker entrypoint)
uv run app restore --yes
```

**Two-step flow for older backups.** A restore loads the schema and data that
were in the dump file. If the backup predates the current code, follow up with
a migration:

```bash
uv run app restore
uv run app migrate
```

**Running in Docker.** Set `VAPI_DOCKER_RESTORE=true` in the container
environment to pull the most recent S3 backup on startup, before migrations
run. Typically pair it with `VAPI_DOCKER_MIGRATE=true` so the schema is also
brought up to date:

```
VAPI_DOCKER_RESTORE=true
VAPI_DOCKER_MIGRATE=true
```

`app restore` reuses `VAPI_AWS_*` credentials. If those are not set and `--file`
is not provided, the command exits with an error.

## Request logging

Every HTTP request emits a single combined log entry containing both request and response data. The fields included in that entry are controlled by `VAPI_LOG__LOG_FIELDS`, an ordered list whose order also determines the order fields appear in the log line.

```bash
VAPI_LOG__LOG_FIELDS='["path","method","query","path_params","client","status_code","duration_ms","request_id","developer_id","error_type","error_detail","invalid_parameters"]'
```

Available fields:

| Source   | Fields                                                                                                                     |
| -------- | -------------------------------------------------------------------------------------------------------------------------- |
| Request  | `path`, `method`, `query`, `path_params`, `client`, `content_type`, `scheme`, `cookies`, `request_body`, `request_headers` |
| Response | `status_code`, `response_body`, `response_headers`                                                                         |
| Computed | `duration_ms`                                                                                                              |
| Scope    | `request_id`, `developer_id`, `operation_id`, `idempotency_key`, `acting_user_id`, `error_type`, `error_detail`, `invalid_parameters` |

`request_body` masks the credential keys in `SENSITIVE_BODY_KEYS` (`src/vapi/constants.py`) at any depth and in any letter case, the same list audit logging redacts. A body that is not valid JSON is logged as-is. `response_body` is masked whole on routes that set the `SENSITIVE_RESPONSE_OPT_KEY` route opt, such as the API key endpoints. The idempotency cache skips those routes too.

The entry's log level follows the response status, so a failed request is one line at the right severity rather than a separate error line:

- `< 400` and routine 4xx (validation, not-found, conflict) → **INFO**
- `401`, `403`, `429` (auth failures, rate-limit rejections) → **WARNING**
- `5xx` (server faults) → **ERROR**

Notes on the scope-derived fields:

- `request_id` matches the `X-Request-Id` response header and the `request_id` stored on audit-log rows, so a single value ties together the log line, the client's response, and the audit trail.
- `developer_id` is the authenticated API client. It is absent on unauthenticated routes (docs, schema, public).
- `operation_id` groups entries by endpoint independent of path-param values, and is present only when the handler defines one.
- `idempotency_key` is logged only on requests that send the `Idempotency-Key` header, and only on cache misses (a cache hit short-circuits before this middleware runs).
- `acting_user_id` is the user a developer acts on behalf of, present only on endpoints whose guard resolves the `On-Behalf-Of` header.
- `error_type` and `error_detail` carry the class and message of a handled error (e.g. `ConflictError` / `already exists`). They are present only on requests that returned a handled error, and they replace the separate error log line that handled errors previously emitted.
- `invalid_parameters` carries the field-level detail of a validation error (`[{"field": ..., "message": ...}]`). It is present only on validation errors that have field detail, so it never appears as an empty list.

### Unhandled exceptions

A handled error becomes a clean response and is captured entirely in the combined entry above. An *unhandled* exception (a bug, e.g. a `KeyError`) is different: it produces two lines. `VAPI_LOG__LOG_EXCEPTIONS` (default `always`) controls this.

- A dedicated **`Uncaught exception`** line at ERROR with the full traceback in the `exception` field, plus the `request_id` and `developer_id` so it correlates with the combined entry.
- The combined request entry itself, at ERROR (the response is a 500), with `error_type` set to the exception class.

Expected client errors (the 4xx classes) are excluded from this traceback logging, so only genuine faults produce a stack trace.

Enabling `request_headers` or `request_body` can log sensitive values. Header and cookie obfuscation is controlled by `VAPI_LOG__OBFUSCATE_HEADERS` and `VAPI_LOG__OBFUSCATE_COOKIES`. Note that `request_headers` logs the raw `Cookie` header unless `Cookie` is added to the obfuscate list.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines and commit process.
