"""
Tests unitaires pour src/scraper.py
"""

import pytest
from src.scraper import PoliteScraper, ScrapeResult


@pytest.mark.asyncio
async def test_robots_allowed():
    scraper = PoliteScraper(delay_seconds=0.1)
    allowed = scraper.is_allowed_by_robots("https://example.com")
    assert allowed is True


def test_robots_longest_match_wins_for_setondji():
    robots = """
User-agent: Googlebot
Disallow: /

User-agent: *
Allow: /
Allow: /explore/opportunites/*
Disallow: /explore
Disallow: /explore/
Disallow: /api/
"""
    assert PoliteScraper._is_allowed_by_robots_text(
        robots, "Mozilla/5.0 (Windows NT 10.0) Chrome/124.0", "/explore/opportunites/types/emploi"
    ) is True
    assert PoliteScraper._is_allowed_by_robots_text(
        robots, "Mozilla/5.0 (Windows NT 10.0) Chrome/124.0", "/explore/opportunites/e_test"
    ) is True
    assert PoliteScraper._is_allowed_by_robots_text(
        robots, "Mozilla/5.0 (Windows NT 10.0) Chrome/124.0", "/explore/institutions/"
    ) is False
    assert PoliteScraper._is_allowed_by_robots_text(
        robots, "Mozilla/5.0 (Windows NT 10.0) Chrome/124.0", "/api/private"
    ) is False


def test_robots_tie_allow_wins_and_dollar_anchor():
    robots = """
User-agent: *
Disallow: /private$
Disallow: /same
Allow: /same
Disallow: /*.pdf$
"""
    ua = "Mozilla/5.0 Chrome/124.0"
    assert PoliteScraper._is_allowed_by_robots_text(robots, ua, "/private") is False
    assert PoliteScraper._is_allowed_by_robots_text(robots, ua, "/private/page") is True
    assert PoliteScraper._is_allowed_by_robots_text(robots, ua, "/same") is True
    assert PoliteScraper._is_allowed_by_robots_text(robots, ua, "/docs/file.pdf") is False
    assert PoliteScraper._is_allowed_by_robots_text(robots, ua, "/docs/file.pdf.txt") is True


@pytest.mark.asyncio
async def test_scraper_real_page():
    # Test avec 0.5 seconde de délai pour tester le scraper en conditions réelles
    async with PoliteScraper(delay_seconds=0.5) as scraper:
        res = await scraper.scrape("https://example.com")
        assert isinstance(res, ScrapeResult)
        assert res.success is True
        assert len(res.html) > 0
        assert "example" in res.html.lower() or "exemple" in res.html.lower()


@pytest.mark.asyncio
async def test_scraper_invalid_url():
    async with PoliteScraper(delay_seconds=0.1) as scraper:
        res = await scraper.scrape("https://cettedressenedoitpastoutafaitexister123456.com")
        assert res.success is False
        assert res.error_message is not None
