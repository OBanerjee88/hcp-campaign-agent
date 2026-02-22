# Contributing to HCP Campaign Agent

Thank you for your interest in contributing. This is a compliance-critical system used in pharmaceutical marketing — contributions are welcome but held to a high standard, especially anything touching consent, audit logging, or agent behaviour.

## Repo

**https://github.com/OBanerjee88/hcp-campaign-agent**

## Quick orientation

Read the [README](README.md) first — particularly the Architecture Decisions section. The [Master Build Plan](docs/) describes what's being built phase by phase.

Key principle: **consent is infrastructure, not a feature**. Every change that could affect whether an HCP gets contacted must be reviewed with that lens.

---

## How to contribute

### 1. Pick an issue

- Browse [open issues](https://github.com/OBanerjee88/hcp-campaign-agent/issues)
- Issues tagged `good first issue` are well-scoped for new contributors
- Comment on the issue before starting — avoids duplicate work
- Issues tagged `compliance` require medical reviewer co-review

### 2. Branch from `develop`

```bash
git clone https://github.com/OBanerjee88/hcp-campaign-agent.git
cd hcp-campaign-agent
git checkout develop
git checkout -b feat/your-feature-name     # features
git checkout -b fix/your-bug-description   # bugfixes
git checkout -b chore/description          # maintenance
```

`main` is production. `develop` is the integration branch. All PRs target `develop`.

### 3. Set up your local environment

Follow the [Quick Start in the README](README.md#quick-start-under-10-minutes). You need Docker Compose and an Anthropic API key.

```bash
cp .env.example .env
# Add your ANTHROPIC_API_KEY to .env
docker compose up -d
```

### 4. Make your changes

#### Backend (Python)

```bash
cd backend
pip install -e ".[dev]"

# Run tests before you start (confirm green baseline)
pytest

# Make your changes, then:
pytest                  # must stay green
ruff check app/         # must be clean
ruff format app/        # auto-format
mypy app/               # type check
```

#### Frontend (TypeScript/Next.js)

```bash
cd frontend
npm install
npm run dev             # start dev server

# Before committing:
npm run type-check
npm run lint
npm run build           # must build cleanly
```

#### Database migrations

If your change adds or alters tables:

```bash
cd backend
# Make your model change first, then:
alembic revision --autogenerate -m "describe your change"
alembic upgrade head    # test forward
alembic downgrade -1    # test rollback
alembic upgrade head    # re-apply
```

Always include both the migration file and a tested rollback in your PR.

### 5. Write tests

- **Coverage target: ≥ 80%** — CI will fail below this
- Tests live in `backend/tests/{api,services,agents,integration}`
- Use `pytest-asyncio` for async tests and `factory-boy` for fixtures
- For consent-related changes, add a specific test that confirms an opted-out HCP cannot be contacted

```python
# Example consent test pattern
async def test_opted_out_hcp_is_not_contactable(db_session):
    hcp = await create_test_hcp(db_session)
    await process_optout(hcp.id, org_id=hcp.org_id, channel="all")
    assert await is_hcp_contactable(hcp.id, org_id=hcp.org_id, channel="email") is False
```

### 6. Open a PR

- Target branch: `develop`
- Fill in the [PR template](.github/PULL_REQUEST_TEMPLATE.md) fully
- Link the issue it closes
- CI must be green before review
- For compliance-tagged issues, tag `@OBanerjee88` for medical reviewer sign-off

---

## What we're building next (Phase 2)

The current priority is **Phase 2 — Backend API implementation**:

- `UserRepository` and `HCPRepository` with full async SQLAlchemy queries
- `ConsentService` — full opt-out processing, suppression check, LIA generation
- `CampaignService` — create, status updates, agent state persistence
- Auth endpoints — register, login, refresh token, password reset
- Alembic migration setup and first migration run

If you want to contribute to Phase 2, pick one service or repository and open an issue to claim it.

---

## Code standards

### Python
- All new code must have type hints
- Use `structlog` for all logging — never `print()`
- Service layer owns business logic — endpoints are thin
- Repository layer owns all DB queries — no raw SQL in services
- Async all the way down — no synchronous DB calls

### TypeScript
- Strict mode enabled — no `any` types
- Use React Query for all server state
- Zod for all form validation
- Components under 200 lines — extract if larger

### Commits
Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add PubMed enrichment to Research Agent
fix: consent record not updated on channel-specific opt-out
chore: bump anthropic SDK to 0.40.0
docs: add compliance architecture decision record
test: add consent bypass penetration tests
migration: add hcp_topic_preferences table
```

---

## Compliance rules for contributors

These are non-negotiable:

1. **Never remove a consent check without replacing it with an equivalent or stronger one**
2. **Never delete from `consent_events` — it is append-only**
3. **Any change to `is_hcp_contactable()` requires a full test run of the 10 UAT consent scenarios**
4. **Opt-out processing must remain atomic** — if the DB update and the log write can't both succeed, neither should
5. **No HCP email address or NPI number in logs** — use `hcp_id` only

Violations of these rules will result in the PR being closed regardless of other quality.

---

## Questions?

Open a [Discussion](https://github.com/OBanerjee88/hcp-campaign-agent/discussions) — not an issue — for questions, ideas, or architectural debates.
