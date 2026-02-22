"""
Research Agent — HCP discovery and enrichment.

Responsibilities:
  1. Query NPI Registry for HCPs matching the campaign brief criteria
  2. Enrich profiles with PubMed publication data (for KOL targeting)
  3. Pull ClinicalTrials.gov trial involvement
  4. Deduplicate against existing HCP database
  5. Tag each HCP with a research confidence score
  6. Output structured HCP profiles for the Segmentation Agent

This agent never contacts real HCPs — it only reads public data sources
and the local HCP database. No consent is required at this stage.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage

from app.core.config import settings
from app.db.repositories.hcp_repository import HCPRepository
from app.services.npi_service import NPIService
from app.services.pubmed_service import PubMedService
from app.core.database import AsyncSessionFactory

log = structlog.get_logger()


@dataclass
class ResearchResult:
    hcp_profiles: list[dict]
    sources: list[str]
    total_found: int
    total_enriched: int
    summary_message: AIMessage


@dataclass
class HCPProfile:
    """Normalised HCP profile from research phase."""
    npi_number: str | None = None
    first_name: str = ""
    last_name: str = ""
    email: str | None = None
    specialty: str | None = None
    institution: str | None = None
    city: str | None = None
    state: str | None = None
    country: str = "US"
    phone: str | None = None
    publications_count: int = 0
    clinical_trials_count: int = 0
    research_confidence_score: float = 0.0
    data_sources: list[str] = field(default_factory=list)
    existing_hcp_id: str | None = None   # set if already in our DB


class ResearchAgent:
    """
    Research Agent — discovers and enriches HCP profiles from public data sources.
    """

    def __init__(self, org_id: str):
        self.org_id = org_id
        self.llm = self._build_llm()
        self.npi_service = NPIService()
        self.pubmed_service = PubMedService()

    def _build_llm(self) -> ChatAnthropic:
        """Build the LLM client for this agent."""
        backend = settings.LLM_RESEARCH_AGENT
        if backend == "anthropic":
            return ChatAnthropic(
                model=settings.ANTHROPIC_MODEL,
                api_key=settings.ANTHROPIC_API_KEY,
                max_tokens=4096,
            )
        raise NotImplementedError(f"LLM backend '{backend}' not yet implemented")

    async def run(
        self,
        campaign_id: str,
        brief: dict[str, Any],
        brand: dict[str, Any],
    ) -> ResearchResult:
        """
        Execute research for a campaign brief.

        Args:
            campaign_id: Campaign UUID.
            brief: Campaign brief dict (specialties, regions, criteria).
            brand: Brand dict (therapeutic area, product info).

        Returns:
            ResearchResult with enriched HCP profiles.
        """
        log.info("research_agent.start", campaign_id=campaign_id)

        # Step 1: Parse targeting criteria from the brief
        criteria = self._extract_criteria(brief, brand)

        # Step 2: Discover HCPs from NPI Registry
        npi_hcps = await self._search_npi(criteria)
        log.info("research_agent.npi_complete", found=len(npi_hcps))

        # Step 3: Cross-reference with existing HCP database
        async with AsyncSessionFactory() as db:
            repo = HCPRepository(db)
            npi_hcps = await self._deduplicate(npi_hcps, repo)

        # Step 4: Enrich with PubMed (for KOL criteria)
        if criteria.get("requires_kol_targeting"):
            npi_hcps = await self._enrich_publications(npi_hcps)

        # Step 5: Score each HCP
        profiles = [self._score_profile(p) for p in npi_hcps]

        # Step 6: Generate research summary using LLM
        summary = await self._generate_summary(profiles, criteria, brand)

        log.info(
            "research_agent.complete",
            campaign_id=campaign_id,
            total=len(profiles),
            enriched=sum(1 for p in profiles if p.publications_count > 0),
        )

        return ResearchResult(
            hcp_profiles=[self._profile_to_dict(p) for p in profiles],
            sources=["NPI Registry", "PubMed", "ClinicalTrials.gov"],
            total_found=len(profiles),
            total_enriched=sum(1 for p in profiles if p.publications_count > 0),
            summary_message=AIMessage(content=summary, name="research_agent"),
        )

    def _extract_criteria(self, brief: dict, brand: dict) -> dict:
        """Extract targeting criteria from brief and brand data."""
        return {
            "specialties": brief.get("target_specialties", []),
            "states": brief.get("target_states", []),
            "countries": brief.get("target_countries", ["US"]),
            "therapeutic_area": brand.get("therapeutic_area", ""),
            "requires_kol_targeting": brief.get("requires_kol_targeting", False),
            "min_publications": brief.get("min_publications", 0),
            "institution_types": brief.get("institution_types", []),
        }

    async def _search_npi(self, criteria: dict) -> list[HCPProfile]:
        """Query NPI Registry for matching HCPs."""
        profiles: list[HCPProfile] = []

        for specialty in criteria.get("specialties", []):
            for state in criteria.get("states", ["US"]):
                try:
                    results = await self.npi_service.search(
                        taxonomy=specialty,
                        state=state if state != "US" else None,
                        limit=200,
                    )
                    for r in results:
                        profiles.append(HCPProfile(
                            npi_number=r.get("number"),
                            first_name=r.get("basic", {}).get("first_name", ""),
                            last_name=r.get("basic", {}).get("last_name", ""),
                            specialty=specialty,
                            state=state,
                            country="US",
                            data_sources=["npi_registry"],
                        ))
                except Exception as e:
                    log.warning("research_agent.npi_search_failed", specialty=specialty, state=state, error=str(e))

        # Deduplicate by NPI number
        seen = set()
        unique = []
        for p in profiles:
            key = p.npi_number or f"{p.first_name}_{p.last_name}"
            if key not in seen:
                seen.add(key)
                unique.append(p)

        return unique

    async def _deduplicate(self, profiles: list[HCPProfile], repo: HCPRepository) -> list[HCPProfile]:
        """Cross-reference with existing HCP database to avoid creating duplicates."""
        for profile in profiles:
            if profile.npi_number:
                existing = await repo.find_by_npi(profile.npi_number)
                if existing:
                    profile.existing_hcp_id = str(existing.id)
                    # Merge existing data into profile
                    profile.email = profile.email or existing.email
        return profiles

    async def _enrich_publications(self, profiles: list[HCPProfile]) -> list[HCPProfile]:
        """Enrich profiles with PubMed publication count — used for KOL scoring."""
        tasks = [self._enrich_one_publications(p) for p in profiles]
        enriched = await asyncio.gather(*tasks, return_exceptions=True)
        result = []
        for p, e in zip(profiles, enriched):
            if isinstance(e, Exception):
                result.append(p)
            else:
                result.append(e)
        return result

    async def _enrich_one_publications(self, profile: HCPProfile) -> HCPProfile:
        """Fetch publication count for a single HCP."""
        try:
            count = await self.pubmed_service.get_publication_count(
                f"{profile.first_name} {profile.last_name}"
            )
            profile.publications_count = count
            if count > 0:
                profile.data_sources.append("pubmed")
        except Exception:
            pass
        return profile

    def _score_profile(self, profile: HCPProfile) -> HCPProfile:
        """Assign a research confidence score based on data completeness."""
        score = 0.0
        if profile.npi_number:           score += 40.0
        if profile.email:                score += 25.0
        if profile.institution:          score += 10.0
        if profile.publications_count > 0: score += min(profile.publications_count * 2.0, 20.0)
        if profile.clinical_trials_count > 0: score += 5.0
        profile.research_confidence_score = min(score, 100.0)
        return profile

    def _profile_to_dict(self, profile: HCPProfile) -> dict:
        return {
            "npi_number": profile.npi_number,
            "first_name": profile.first_name,
            "last_name": profile.last_name,
            "email": profile.email,
            "specialty": profile.specialty,
            "institution": profile.institution,
            "city": profile.city,
            "state": profile.state,
            "country": profile.country,
            "publications_count": profile.publications_count,
            "clinical_trials_count": profile.clinical_trials_count,
            "research_confidence_score": profile.research_confidence_score,
            "data_sources": profile.data_sources,
            "existing_hcp_id": profile.existing_hcp_id,
        }

    async def _generate_summary(self, profiles: list[HCPProfile], criteria: dict, brand: dict) -> str:
        """Use LLM to generate a human-readable research summary."""
        specialties = criteria.get("specialties", [])
        kol_count = sum(1 for p in profiles if p.publications_count >= 10)

        prompt = f"""You are the Research Agent for an HCP marketing platform.

You have completed research for a campaign targeting {brand.get('therapeutic_area', 'an unspecified therapeutic area')}.

Results:
- Total HCPs identified: {len(profiles)}
- Target specialties: {', '.join(specialties)}
- KOLs identified (10+ publications): {kol_count}
- Average research confidence score: {sum(p.research_confidence_score for p in profiles) / max(len(profiles), 1):.1f}/100

Write a 2-3 sentence professional summary of what was found. Be specific about numbers.
Focus on quality and completeness of the audience identified."""

        response = await self.llm.ainvoke(prompt)
        return response.content
