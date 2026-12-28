"""Tests des nouveaux comportements d'extraction (multi-types, cartes <a>, déduplication)."""

import pytest

from src.sources import SourceManager


def test_new_sources_config_and_types():
    mgr = SourceManager("config/sources.yaml")

    expected = {
        "greatyop_formations": "formation",
        "greatyop_stages_emplois": "auto",
        "setondji_emploi": "emploi",
        "setondji_formation": "formation",
        "setondji_stage": "stage",
        "setondji_bourse": "bourse",
        "ausbildung_de": "formation",
        "vueradar_emplois": "emploi",
        "vueradar_formations": "formation",
        "emploisbenin": "auto",
    }
    for name, opp_type in expected.items():
        src = mgr.get_source(name)
        assert src is not None, name
        assert src["opportunity_type"] == opp_type

    assert mgr.get_source("setondji_emploi")["allow_source_as_official_link"] is True
    assert mgr.get_source("ausbildung_de")["allow_source_as_official_link"] is True
    # Les sources historiques restent des bourses par défaut.
    for historical in ("greatyop", "scholarships365", "scholarshipscorner", "maboursedetudes", "mastere_tn", "youthmedia"):
        assert mgr.get_source(historical)["opportunity_type"] == "bourse"

    # Nouvelles sources par pays (Côte d'Ivoire, Sénégal, Cameroun, Canada, Belgique, Allemagne).
    country_sources = {
        "eformation_bourses": "bourse",
        "emploiivoire": "auto",
        "afri_carrieres_cote_d_ivoire": "auto",
        "emploidakar": "auto",
        "guichetjeunesse": "auto",
        "opportunitesausenegal": "auto",
        "noken_senegal": "auto",
        "afri_carrieres_senegal": "auto",
        "emploiscameroun": "auto",
        "emploiscameroun_stages": "stage",
        "emploijeune_cameroun": "auto",
        "afri_carrieres_cameroun": "auto",
        "educanada_bourses": "bourse",
        "educanada_actualites": "bourse",
        "jobbank_canada": "auto",
        "studyinbelgium_bourses": "bourse",
        "vliruos_bourses": "bourse",
        "wbi_bourses": "auto",
        "azubiyo_ausbildung": "formation",
        "goausbildung_jobs": "auto",
    }
    for name, opp_type in country_sources.items():
        src = mgr.get_source(name)
        assert src is not None, name
        assert src["opportunity_type"] == opp_type, name
        assert src["enabled"] is True, name
        assert src.get("allow_source_as_official_link") is True, name

    assert mgr.get_source("jobbank_canada")["clean_link_regex"] == r";jsessionid=[^?/#]+"
    assert mgr.get_source("emploidakar")["sitemap_filter"] == "/offre-demploi/"
    assert len(mgr.sources) >= 46


def test_extract_anchor_card_setondji_and_deduplicate():
    mgr = SourceManager("config/sources.yaml")
    src = mgr.get_source("setondji_emploi")

    html_sample = """
    <html><body>
      <a class="Ni7yVW_card" href="/explore/opportunites/e_test">
        <h3 class="Ni7yVW_title">L'IITA recrute un Responsable Financier</h3>
        <span class="Ni7yVW_summary">Date limite : 31 décembre 2027. Poste basé à Cotonou.</span>
      </a>
      <a class="Ni7yVW_card" href="/explore/opportunites/e_test">
        <h3 class="Ni7yVW_title">Doublon de la même offre</h3>
        <span class="Ni7yVW_summary">À ignorer.</span>
      </a>
    </body></html>
    """
    candidates = mgr.extract_from_html(src, html_sample, src["url"])
    assert len(candidates) == 1
    c = candidates[0]
    assert c.title == "L'IITA recrute un Responsable Financier"
    assert c.official_link == "https://www.setondji.org/explore/opportunites/e_test"
    assert c.opportunity_type == "emploi"
    assert "31 décembre 2027" in (c.deadline or "")


def test_extract_title_deadline_vueradar():
    mgr = SourceManager("config/sources.yaml")
    src = mgr.get_source("vueradar_emplois")
    html_sample = """
    <article class="jc">
      <h3 class="jc-t"><a href="https://vueradar.org/offres/fhi-360/">FHI 360 recrute un Technical Advisor (avant le 7 janvier 2027)</a></h3>
      <p class="jc-co">FHI 360</p>
    </article>
    """
    candidates = mgr.extract_from_html(src, html_sample, src["url"])
    assert len(candidates) == 1
    c = candidates[0]
    assert c.opportunity_type == "emploi"
    assert c.deadline == "7 janvier 2027"


def test_extract_auto_classification_and_fallback():
    mgr = SourceManager("config/sources.yaml")
    src = {
        "name": "test_auto",
        "article_selector": "article",
        "title_selector": "h3 a",
        "link_selector": "h3 a",
        "snippet_selector": "p",
        "deadline_selector": ".deadline",
        "opportunity_type": "auto",
        "fallback_opportunity_type": "emploi",
    }
    html_sample = """
    <html><body>
      <article><h3><a href="/stage-data">Stage data analyst</a></h3><p>Mission de 6 mois.</p></article>
      <article><h3><a href="/developpeur">Développeur Python</a></h3><p>Poste basé à Cotonou.</p></article>
    </body></html>
    """
    candidates = mgr.extract_from_html(src, html_sample, "https://example.org/")
    assert [c.opportunity_type for c in candidates] == ["stage", "emploi"]


def test_eformation_extracts_deadline_from_snippet():
    mgr = SourceManager("config/sources.yaml")
    src = mgr.get_source("eformation_bourses")
    html_sample = """
    <ul class="mrklm-ori-track">
      <li class="mrklm-ori-trow">
        <span class="mrklm-ori-tname"><a href="/bourses/eiffel/">Bourse Eiffel 2027 : dates, montant et conditions</a></span>
        <span class="mrklm-ori-twhen">Inscriptions ouvertes — Date limite de dépôt par les établissements à Campus France : 6 janvier 2027 (J-14) · campusfrance.org</span>
      </li>
    </ul>
    """
    candidates = mgr.extract_from_html(src, html_sample, src["url"])
    assert len(candidates) == 1
    c = candidates[0]
    assert c.title == "Bourse Eiffel 2027 : dates, montant et conditions"
    assert c.official_link == "https://eformation.net/bourses/eiffel/"
    assert c.deadline == "6 janvier 2027"
    assert c.opportunity_type == "bourse"


def test_jobbank_cleans_jsessionid_from_link():
    mgr = SourceManager("config/sources.yaml")
    src = mgr.get_source("jobbank_canada")
    html_sample = """
    <article class="action-buttons">
      <a class="resultJobItem" href="/jobsearch/jobposting/50981196;jsessionid=ACCB0E577B67F32938BEDF683985A9EB.jobsearch76?source=searchresults">
        <h3 class="title"><span class="noctitle"> dishwasher </span></h3>
      </a>
      <ul class="list-unstyled">
        <li class="date">December 23, 2026</li>
        <li class="business">Restaurant Test</li>
      </ul>
    </article>
    """
    candidates = mgr.extract_from_html(src, html_sample, src["url"])
    assert len(candidates) == 1
    c = candidates[0]
    assert "jsessionid" not in c.official_link
    assert c.official_link == "https://www.jobbank.gc.ca/jobsearch/jobposting/50981196?source=searchresults"
    assert c.opportunity_type == "emploi"


@pytest.mark.asyncio
async def test_sitemap_sorts_by_lastmod_and_filters(monkeypatch):
    from src.scraper import ScrapeResult

    mgr = SourceManager("config/sources.yaml")
    sitemap_xml = """
    <urlset>
      <url><loc>https://www.emploidakar.com/offre-demploi/ancienne/</loc><lastmod>2026-01-01T08:00:00+00:00</lastmod></url>
      <url><loc>https://www.emploidakar.com/offre-demploi/recente/</loc><lastmod>2026-12-20T08:00:00+00:00</lastmod></url>
      <url><loc>https://www.emploidakar.com/autre-page/</loc><lastmod>2026-12-23T08:00:00+00:00</lastmod></url>
      <url><loc>https://www.emploidakar.com/offre-demploi/moyenne/</loc><lastmod>2026-06-01T08:00:00+00:00</lastmod></url>
    </urlset>
    """

    class FakeResponse:
        status_code = 200
        text = sitemap_xml

    monkeypatch.setattr("requests.get", lambda *args, **kwargs: FakeResponse())

    class FakeScraper:
        async def scrape(self, url):
            return ScrapeResult(
                url=url,
                success=True,
                status_code=200,
                html=f"<html><body><h1>Offre {url}</h1><p>Description de l'offre.</p></body></html>",
            )

    candidates = await mgr.scrape_source(FakeScraper(), "emploidakar")
    links = [c.official_link for c in candidates]
    assert links == [
        "https://www.emploidakar.com/offre-demploi/recente/",
        "https://www.emploidakar.com/offre-demploi/moyenne/",
        "https://www.emploidakar.com/offre-demploi/ancienne/",
    ]
