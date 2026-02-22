#!/usr/bin/env bash
# =============================================================================
# HCP Campaign Agent — Initial Git Setup
# Run this once after unzipping the Phase 1 archive.
# =============================================================================

set -e

REPO_URL="https://github.com/OBanerjee88/hcp-campaign-agent.git"
REPO_SSH="git@github.com:OBanerjee88/hcp-campaign-agent.git"

echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║         HCP Campaign Agent — Git Setup                  ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# Check if already a git repo
if [ -d ".git" ]; then
  echo "✓ Git repo already initialised"
else
  git init
  echo "✓ Git repo initialised"
fi

# Set remote
if git remote get-url origin &>/dev/null; then
  echo "✓ Remote 'origin' already set: $(git remote get-url origin)"
else
  git remote add origin "$REPO_URL"
  echo "✓ Remote set to $REPO_URL"
fi

# Stage everything
git add .

# Commit if there are staged changes
if git diff --cached --quiet; then
  echo "✓ Nothing new to commit"
else
  git commit -m "feat: Phase 1 — monorepo scaffold, Docker stack, agent graph, CI pipeline

- Full directory structure (backend, frontend, agents, infra, db, docs)
- docker-compose.yml — single command starts all 9 services
- FastAPI application with 15 routed endpoint modules
- LangGraph 6-agent orchestration graph with Redis checkpointing
- Research Agent — NPI Registry + PubMed enrichment
- Celery worker + beat scheduler (agents, deployments, analytics, scheduled queues)
- Consent Engine SQL migration (002) + SQLAlchemy models + Pydantic schemas
- JWT auth + RBAC dependency injection
- GitHub Actions CI pipeline (lint, test, migration check, Docker build)
- .env.example with all 60+ environment variables documented
- README with full Quick Start guide

Phase 1 Gate: docker compose up starts all services cleanly.
Phase 2 next: Full FastAPI backend implementation."
  echo "✓ Phase 1 committed"
fi

# Push
echo ""
echo "Pushing to GitHub..."
git branch -M main
git push -u origin main

echo ""
echo "✅ Done! Your repo is live at:"
echo "   https://github.com/OBanerjee88/hcp-campaign-agent"
echo ""
echo "Next steps:"
echo "  1. Go to Settings → Branches → Add rule for 'main'"
echo "     ☑ Require a pull request before merging"
echo "     ☑ Require status checks to pass (select: All Checks Passed)"
echo ""
echo "  2. Go to Settings → Secrets → Actions → New repository secret"
echo "     Name:  ANTHROPIC_API_KEY_TEST"
echo "     Value: [a test Anthropic API key with a spend limit]"
echo ""
echo "  3. Check your CI is green:"
echo "     https://github.com/OBanerjee88/hcp-campaign-agent/actions"
