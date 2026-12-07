"""Web Search & Web Scraping service respecting robots.txt, rate limits, URL & timestamp tracking."""

from __future__ import annotations

import time
import urllib.robotparser
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from esg_platform.config import ENABLE_WEB_TOOLS
from esg_platform.services.document_extractor import utc_now_iso

# Curated public ESG reference endpoints (used only when web tools are explicitly enabled)
CURATED_ESG_SOURCES: list[dict[str, str]] = [
    {
        "title": "CEA CO2 Baseline Database for Indian Power Sector",
        "url": "https://cea.nic.in/cdm-co2-baseline-database/",
        "topic": "Scope 2 India Grid Emission Factor",
    },
    {
        "title": "SEBI BRSR Framework Reference",
        "url": "https://www.sebi.gov.in/",
        "topic": "BRSR Principle 1-9 Disclosures",
    },
]


def discover_external_sources(queries: list[str], enabled: bool | None = None) -> dict[str, Any]:
    """Discover permitted external ESG sources or transparently report offline/disabled state."""
    is_enabled = ENABLE_WEB_TOOLS if enabled is None else enabled
    if not is_enabled:
        return {
            "status": "offline_disabled",
            "urls_discovered": [],
            "reason": (
                "External web search is disabled by default (ESG_ENABLE_WEB_TOOLS=false) "
                "to keep execution deterministic and offline-safe. Local versioned factor registry used."
            ),
        }

    return {
        "status": "completed",
        "urls_discovered": [
            {**src, "matched_query": queries[0] if queries else "ESG reference", "discovered_at": utc_now_iso()}
            for src in CURATED_ESG_SOURCES
        ],
        "reason": "Curated ESG regulatory sources queued for robots.txt-compliant verification.",
    }


def scrape_permitted_urls(
    urls: list[str],
    respect_robots: bool = True,
    rate_limit_seconds: float = 0.5,
) -> dict[str, Any]:
    """Fetch permitted web pages respecting robots.txt and rate limits with full provenance."""
    if not urls:
        return {
            "status": "skipped_no_urls",
            "scraped_records": [],
            "skipped_urls": [],
        }

    scraped: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    user_agent = "ESGEvidencePlatformBot/1.0"

    for idx, url in enumerate(urls):
        if idx > 0 and rate_limit_seconds > 0:
            time.sleep(rate_limit_seconds)
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        if respect_robots:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(robots_url)
            try:
                rp.read()
                if not rp.can_fetch(user_agent, url):
                    skipped.append({"url": url, "reason": "disallowed_by_robots_txt"})
                    continue
            except Exception as exc:
                skipped.append({"url": url, "reason": f"robots_check_unavailable: {exc}"})
                continue

        try:
            resp = requests.get(url, headers={"User-Agent": user_agent}, timeout=8)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")
            text = " ".join(soup.get_text(" ", strip=True).split())[:1500]
            scraped.append(
                {
                    "url": url,
                    "status_code": resp.status_code,
                    "retrieved_at": utc_now_iso(),
                    "text_excerpt": text,
                }
            )
        except Exception as exc:
            skipped.append({"url": url, "reason": f"fetch_error: {exc}"})

    return {
        "status": "completed" if scraped else "unavailable",
        "scraped_records": scraped,
        "skipped_urls": skipped,
    }
