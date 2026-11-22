# CLAUDE.md

Valentina Noir: REST API for World of Darkness tabletop games. Litestar, PostgreSQL (Tortoise ORM), Redis. Source in `src/vapi/`, docs in `docs/`, tasks in `duties.py`.

## Commands

Run every task as `uv run duty <task>`, not bare `duty`, which can resolve to another checkout's `.venv` and lint or test the wrong source. `uv run duty --list` shows all tasks.

```bash
# Stack: one Compose stack per checkout (api, postgres, redis, s3). Ports 24100 + 10 * slot, main is slot 0
uv run duty up                # Build, start, fill an empty db (main populates, worktree copies main), migrate
uv run duty up debug=true     # API under debugpy on port +7, no reload
uv run duty down              # Stop the stack and its test servers, keep data
uv run duty reset             # Delete data and rebuild (main: populate, worktree: recopy main)
uv run duty reset fresh=true  # Worktree: rebuild from populate with new IDs and keys
uv run duty info              # URLs, ports, API keys, company and user IDs
uv run duty logs              # Also: psql, redis-cli, envs (every stack on this machine)

# Need the stack up; the app runs only in the api container
uv run duty migrate           # Apply migrations, then seed reference data
uv run duty seed              # Re-seed reference data only
uv run duty makemigrations    # Generate migrations from model changes
uv run duty populate          # Replace all data with test data and new keys (script options after `--`)
uv run duty developer username=<u> email=<e> [admin=true]

# Worktrees: each gets its own slot, stack, and copy of main's data
uv run duty worktree branch=<name>             # Create .worktrees/<name>; then cd there and `uv run duty up`
uv run duty worktree-teardown [branch=<name>]  # Remove worktree, containers, volumes; keep the branch

# Quality
uv run duty lint              # ruff, ty, typos, prek
uv run duty fix               # ruff autofixes and formatting
uv run duty test              # Start this checkout's test servers, run tests with coverage
uv run duty test -- -n 0 -v -s -x
uv run duty check             # lint + full suite (the pre-push hook)
```

Lint and test checks run through gate-cache and skip when they already passed on the same inputs. ruff, format, and ty key on `PY_GATE_PATHS`, `test` on `TEST_GATE_PATHS` (`duties.py`). When a check starts reading a file outside its paths, add the file there; run `uv run gate-cache --skill` before changing a gate. Force a re-run with `GATE_CACHE_DISABLE=1`.

## Workflow

- Plans, designs, and specs never go in the repository, including `docs/superpowers/`.
- Railway deploy settings live in the Railway service. No `railway.toml` or `railway.json`.
- Pushing to a contributor's fork: add `--no-follow-tags` (`push.followTags=true` would send every old release tag) and push through a named remote, not a bare URL (the commitizen pre-push hook gets an empty commit range when local and remote branch names differ).

## Code rules

- No `from __future__ import annotations` in controllers, dependency providers, or any file whose types appear in Litestar handler signatures. Litestar resolves type hints at runtime.
- Archived (soft-deleted) rows never appear in API responses outside the global admin domain. Filter `is_archived=False` in list endpoints, detail lookups (`_find_or_404`), and child resources embedded via `active_prefetch`. No query parameter, include option, or other way to request archived rows.
- Audit log: app-level `post_data_update_middleware` runs `post_data_update_hook` for every successful POST, PUT, PATCH, and DELETE before the response starts, so a read right after a write never hits a stale cache. Opt a route out with `opt={SKIP_POST_DATA_UPDATE_OPT_KEY: True}`. The hook fills entity_type, operation, FK columns, and description from path params and method. Enrich an entry with `request.state.audit_description` (text) and `request.state.audit_changes` (`{"field": {"old": x, "new": y}}`). Details: `src/vapi/domain/hooks/audit_helpers.py`.
- A mutating endpoint whose guard requires the `On-Behalf-Of` header (e.g. `user_can_manage_campaign`, `user_character_player_or_storyteller_guard`) takes `acting_user: User` in its signature even when unused, so OpenAPI documents the header as required. Mark it `# noqa: ARG002`.
- Every `ManyToManyField` sets `through="j_<model>_<field>"`. Renaming `through=` generates a safe `AlterField` (table rename, no data loss).
- Triggers, partial unique indexes, and other raw SQL the models cannot express go in both a `RunSQL` op in a forward migration and `install_schema_extras()` in `src/vapi/lib/database.py`, from one shared SQL constant. Existing databases replay migrations; fresh ones (tests, `duty reset`, first `app migrate`) run `Tortoise.generate_schemas()` and skip every migration.
- PATCH handlers validate every input before saving any field; a later validation error would leave a partial write. Save with `save_active_patch` and soft-delete one row with `archive_active` (`src/vapi/lib/patch.py`). Both lock and reload the row so a stale copy cannot overwrite a concurrent edit or undo a parent's cascade archive.
- PostgreSQL `text` and `jsonb` reject NUL (U+0000). Replace NUL with U+FFFD in user-supplied strings bound for those columns; `sanitize_json` in `src/vapi/lib/redaction.py` does this for JSON.
- A union-typed response field needs an entry in `TAGGED_UNIONS` (`src/vapi/openapi/refine.py`), or its OpenAPI schema has no `discriminator`.
- `EXPIRE` with `NX` or `GT` needs Redis 7+ (production runs 8). Put a comment naming the Redis 7 minimum next to each use.

### Modeling game concepts below a trait

Decide by character ownership, not display:

- Owned at a value (bought with XP, on a sheet, rolled): a `Trait`, grouped under a `TraitSubcategory` when it needs a parent (merits and flaws under thematic subcategories, Hunter Edge perks under their Edge, background advantages under their background). Only `Trait` and `CharacterTrait` carry cost, value, pool, and sheet machinery.
- Only describes what a rating means, never owned: reference data on the parent. Variable-size sets are `TraitPower`-style child rows (Discipline and path dot powers); small fixed named sets are nullable columns on the reference model (clan bane and compulsion, `gift_*`).
- Never mix them: no cost or value fields on descriptive child tables, no generic "sub-trait" entity with discriminator flags.
- Accepted exception: Hunter Edges carry `pool` and `system` and are rolled, but are `TraitSubcategory` rows because their Perks must be ownable `Trait`s and traits have no trait-to-trait parent. Recording "character owns Edge X" directly is a deliberate refactor, not a workaround.

## Testing

- `uv run duty test` starts this checkout's `postgres-test` and `redis-test` services and leaves them up. Bare `uv run pytest <file>` finds them once `duty test` has run in the checkout (and again after `duty down`). `VAPI_TEST_POSTGRES_PORT` and `VAPI_TEST_REDIS_PORT` (both or neither) point at other servers.
- Default run is parallel (`-n auto --dist loadfile`). Marker: `@pytest.mark.serial`.
- The full suite is slow. During development run single files: `uv run pytest tests/unit/domain/services/test_character_trait_svc.py -v -n 0`. Commit freely; the suite runs on pre-push. Run `uv run duty test` once before finishing; a pass on the same tree lets the push hook skip it.
- No `pytest.skip()` or `pytest.mark.skip`. Missing seed data fails the test. Assert only in the `# Then` section, never to guard seed data.
- Create database objects with the factory fixtures in `tests/fixture_models.py`, never `Model.create()` or `Model.save()` in a test body. A factory that creates constant data (traits, concepts, anything seeded at bootstrap) cleans up after itself; per-test cleanup skips constant tables.
- Integration tests cover a whole endpoint: routing, guards, status codes, request and response wiring. Test field behavior, defaults, normalization, DTO serialization, and patch logic with unit tests against the model, DTO, or service. An endpoint with an integration test gets unit tests for new field behavior, not more integration tests.

## Documentation

- `docs/` (Zensical, published to GitHub Pages) is for API consumers who hold an `X-API-KEY` and nothing else. After every change to API behavior, update the affected `docs/` pages.
- Never put maintainer or operator concerns in `docs/`: env vars, server config, deployment, migrations, internal architecture. Those go in `README.md`.
