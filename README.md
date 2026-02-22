# HCP Campaign Agent

**Autonomous multi-channel marketing platform for Healthcare Professionals.**

An open-source AI agent platform that plans, creates, validates, and deploys compliant HCP marketing campaigns across email, CLM/eDetailing, rep enablement, and programmatic display — with zero dependency on proprietary CRM or CLM infrastructure.

[![CI](https://github.com/OBanerjee88/hcp-campaign-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/OBanerjee88/hcp-campaign-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

---

## What it does

| Agent | Responsibility |
|---|---|
| **Research** | Discovers HCPs from NPI Registry, PubMed, ClinicalTrials.gov and CSV imports |
| **Segmentation** | Builds audience segments with consent filtering — only contactable HCPs reach campaigns |
| **Content** | Generates email, CLM slides, rep briefs, display ads, and landing pages |
| **Compliance** | Validates all content against your approved claims library and regulatory rulesets |
| **Deploy** | Sends across all channels. Falls back to a ZIP export if no API credentials are configured |
| **Analytics** | Tracks engagement and feeds signals back into segmentation scoring |

---

## Prerequisites

- Docker & Docker Compose v2+
- Node.js 20+ (for frontend development)
- Python 3.12+ (for backend development)
- An Anthropic API key (get one at [console.anthropic.com](https://console.anthropic.com))

---

## Quick Start (under 10 minutes)

### 1. Clone and configure

```bash
git clone https://github.com/OBanerjee88/hcp-campaign-agent.git
cd hcp-campaign-agent

# Copy the environment template
cp .env.example .env
```

### 2. Add your Anthropic API key

Open `.env` and set:

```
ANTHROPIC_API_KEY=your_key_here
```

Everything else works with the defaults for local development.

### 3. Start all services

```bash
docker compose up -d
```

This starts: PostgreSQL, Redis, MinIO, ChromaDB, Mailpit, the FastAPI backend, Celery workers, and the Next.js frontend.

**Wait about 30 seconds** for all services to be healthy, then:

```bash
docker compose ps   # all services should show "healthy" or "running"
```

### 4. Verify it's working

| Service | URL |
|---|---|
| **App** | http://localhost:3000 |
| **API docs** | http://localhost:8000/docs |
| **Health check** | http://localhost:8000/health |
| **Email sandbox** | http://localhost:8025 (Mailpit) |
| **File storage** | http://localhost:9001 (MinIO console) |

### 5. Create your first organisation

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "admin@yourorganisation.com",
    "password": "yourpassword",
    "full_name": "Your Name",
    "organisation_name": "Your Company"
  }'
```

You're ready to go. Open http://localhost:3000 and log in.

---

## Repository Structure

```
hcp-campaign-agent/
├── backend/                    # FastAPI application
│   ├── app/
│   │   ├── api/v1/            # REST API endpoints
│   │   │   ├── endpoints/     # One file per resource
│   │   │   └── router.py      # Aggregated router
│   │   ├── agents/            # LangGraph agent implementations
│   │   │   ├── orchestrator/  # Graph definition
│   │   │   ├── research/
│   │   │   ├── segmentation/
│   │   │   ├── content/
│   │   │   ├── compliance/
│   │   │   ├── deploy/
│   │   │   └── analytics/
│   │   ├── core/              # Config, DB, security
│   │   ├── db/                # SQLAlchemy models and repositories
│   │   ├── schemas/           # Pydantic request/response schemas
│   │   ├── services/          # Business logic layer
│   │   └── workers/           # Celery tasks
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
│
├── frontend/                  # Next.js 14 application
│   ├── app/                   # App router pages
│   │   ├── dashboard/         # Main campaign dashboard
│   │   ├── rep-portal/        # Field rep mobile interface
│   │   └── preference-centre/ # HCP self-service consent management
│   ├── components/            # Reusable UI components
│   ├── lib/                   # API client, utilities
│   └── types/                 # TypeScript type definitions
│
├── db/                        # Database migrations
│   ├── migrations/            # SQL migration files (001, 002, ...)
│   └── seeds/                 # Seed data for dev and demo
│
├── infra/                     # Infrastructure as code
│   ├── docker/                # Nginx configs, docker utilities
│   ├── k8s/                   # Kubernetes manifests
│   └── terraform/             # AWS infrastructure (EKS, RDS, etc.)
│
├── .github/
│   └── workflows/ci.yml       # CI pipeline
│
├── docker-compose.yml         # Local development stack
├── .env.example               # Environment variable template
└── README.md
```

---

## Development Workflow

### Backend (Python/FastAPI)

```bash
cd backend

# Install dependencies
pip install -e ".[dev]"

# Run with hot reload (outside Docker, pointing at Docker services)
DATABASE_URL=postgresql+asyncpg://hcp_user:hcp_dev_password@localhost:5432/hcp_agent \
REDIS_URL=redis://:hcp_redis_dev@localhost:6379/0 \
uvicorn app.main:app --reload

# Run tests
pytest

# Run tests with coverage
pytest --cov=app --cov-report=html

# Lint
ruff check app/
ruff format app/

# Type check
mypy app/
```

### Frontend (Next.js/TypeScript)

```bash
cd frontend

# Install dependencies
npm install

# Run dev server (outside Docker)
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev

# Type check
npm run type-check

# Lint
npm run lint

# Build
npm run build
```

### Database migrations

```bash
cd backend

# Create a new migration
alembic revision --autogenerate -m "describe your change"

# Apply migrations
alembic upgrade head

# Rollback one step
alembic downgrade -1

# Show migration history
alembic history
```

### Running the agent pipeline manually

```bash
# From the backend directory with correct env vars:
python -c "
import asyncio
from app.agents.orchestrator.graph import run_campaign

asyncio.run(run_campaign(
    campaign_id='test-001',
    org_id='your-organisation-uuid',
    initial_state={...}
))
"
```

---

## Environment Variables

All variables are documented in `.env.example`. Key ones:

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Claude API key for all agents |
| `DATABASE_URL` | Yes | PostgreSQL async connection string |
| `REDIS_URL` | Yes | Redis connection string |
| `APP_SECRET_KEY` | Yes | Random 32+ char string |
| `JWT_SECRET_KEY` | Yes | Random 32+ char string |
| `STRIPE_SECRET_KEY` | For billing | Stripe API key |
| `SENDGRID_API_KEY` | Optional | For email deploy (SMTP works without) |

---

## Consent & Compliance

This platform is built consent-first. Every HCP has a consent record before any campaign can reach them. Key principles:

- The `is_hcp_contactable()` PostgreSQL function is the **single source of truth** — all agents call it before contacting anyone
- Opt-outs are processed atomically and reflected within 30 seconds
- Every consent change is logged in an immutable audit trail
- The Compliance Agent validates every asset before deployment

For GDPR/DPDP compliance guidance, see [docs/compliance.md](docs/compliance.md).

---

## Architecture Decisions

**Why LangGraph?** Stateful graphs that can pause and resume. When the compliance agent fails and needs human review, the campaign state is checkpointed to Redis and can be resumed exactly where it left off.

**Why PostgreSQL is the consent authority?** The `is_hcp_contactable()` DB function is faster than any application-layer check and runs atomically. Even if there's a bug in Python code, the DB function can't be bypassed.

**Why export packages when no API credentials exist?** The platform should work offline. If you haven't configured SendGrid or Google Ads, you still get a deployable ZIP of all assets.

**Why pluggable LLM?** The `LLM_*_AGENT` env vars let you swap Claude for OpenAI or a local Ollama model per-agent without touching code. Useful for cost optimisation at scale.

---

## Contributing

1. Fork the repo and create a feature branch from `develop`
2. All PRs require: tests passing, lint clean, coverage ≥ 80%
3. Consent-related changes require a medical reviewer sign-off in the PR
4. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide

---

## License

MIT — see [LICENSE](LICENSE)

---

## Support

- [GitHub Issues](https://github.com/OBanerjee88/hcp-campaign-agent/issues) — bugs and feature requests
- [GitHub Discussions](https://github.com/OBanerjee88/hcp-campaign-agent/discussions) — questions and ideas
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to contribute code
