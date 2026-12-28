"""Tests unitaires pour l'enrichissement des bourses."""

import json
from types import SimpleNamespace

from src import ai_enricher
from src.ai_enricher import AIEnricher


def test_client_uses_bounded_timeout_and_disables_retries(monkeypatch):
    captured = {}

    def fake_client(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(ai_enricher.genai, "Client", fake_client)

    AIEnricher()

    options = captured["http_options"]
    assert options.timeout == ai_enricher.GEMINI_TIMEOUT_MS
    assert options.retry_options.attempts == 1


def test_enrich_uses_official_page_context_without_inventing_details():
    official_context = "Dell Scholars: candidats issus de foyers à faibles revenus; bourse de 20 000 $."
    captured_prompt = {}

    class FakeModels:
        def generate_content(self, model, contents):
            captured_prompt["text"] = contents
            return SimpleNamespace(text=json.dumps({
                "organisme": "Dell Scholars Program",
                "description": "Programme de bourses Dell.",
                "montant": "20 000 $",
                "type_financement": "Partiellement financé",
                "niveau_etudes": ["Licence"],
                "domaine_etudes": [],
                "criteres": [],
                "avantages": [],
                "couverture": [],
                "documents_requis": [],
                "processus": [],
                "filieres": []
            }))

    enricher = AIEnricher.__new__(AIEnricher)
    enricher.client = SimpleNamespace(models=FakeModels())

    result = enricher.enrich(
        title="Programme de Bourses Dell",
        official_link="https://example.org/dell",
        country="États-Unis",
        deadline="2027-01-15",
        scraped_context=official_context
    )

    assert result["montant"] == "20 000 $"
    assert official_context in captured_prompt["text"]
    assert "N'invente aucun montant, critère" in captured_prompt["text"]


def _enricher_with_payload(payload, prompt_capture):
    class FakeModels:
        def generate_content(self, model, contents):
            prompt_capture["text"] = contents
            return SimpleNamespace(text=json.dumps(payload, ensure_ascii=False))

    enricher = AIEnricher.__new__(AIEnricher)
    enricher.client = SimpleNamespace(models=FakeModels())
    return enricher


def test_enrich_formation_normalizes_meta_and_defaults():
    captured = {}
    enricher = _enricher_with_payload({
        "organisme": "Centre de formation",
        "description": "Alternance rémunérée.",
        "type_financement": "Entièrement financé",
        "niveau_etudes": [],
        "formation_meta": {
            "nature": "contrat de formation rémunéré",
            "remuneration": "900 €/mois",
            "duree": "2 ans",
            "inconnue": "x"
        },
        "filieres": ["Développement web"]
    }, captured)

    result = enricher.enrich(
        title="Ausbildung développeur web",
        official_link="https://example.de/ausbildung",
        country="Allemagne",
        deadline="2027-03-01",
        scraped_context="Contrat de 2 ans rémunéré 900 €/mois.",
        opportunity_type="formation"
    )

    assert "formation_meta" in captured["text"]
    assert "N'invente aucun montant, critère" in captured["text"]
    assert result["formation_meta"]["nature"] == "contrat_formation_remunere"
    assert result["formation_meta"]["remuneration"] == "900 €/mois"
    assert "inconnue" not in result["formation_meta"]
    assert result["type_financement"] == "Partiellement financé"
    assert result["niveau_etudes"] == ["Tous niveaux"]
    assert "emploi_meta" not in result


def test_enrich_emploi_forces_non_finance_and_meta_types():
    captured = {}
    enricher = _enricher_with_payload({
        "organisme": "Acme",
        "description": "Poste CDI.",
        "type_financement": "Entièrement financé",
        "niveau_etudes": ["Master"],
        "emploi_meta": {
            "entreprise": "Acme",
            "contrat": "CDI",
            "teletravail": "oui",
            "visaSponsorise": "non",
            "postesDisponibles": "2"
        }
    }, captured)

    result = enricher.enrich(
        title="Développeur Python",
        official_link="https://example.com/job",
        country="France",
        deadline="2027-03-01",
        scraped_context="CDI, télétravail possible, 2 postes.",
        opportunity_type="emploi"
    )

    assert "emploi_meta" in captured["text"]
    assert result["type_financement"] == "Non financé"
    assert result["niveau_etudes"] == ["Master"]
    assert result["emploi_meta"]["teletravail"] is True
    assert result["emploi_meta"]["visaSponsorise"] is False
    assert result["emploi_meta"]["postesDisponibles"] == 2
    assert "formation_meta" not in result