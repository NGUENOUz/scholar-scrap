"""Tests du module multi-types opportunities.py."""

from src.opportunities import (
    classify_opportunity_type,
    default_niveau_etudes,
    default_type_financement,
    extract_continent,
    normalize_emploi_meta,
    normalize_formation_meta,
    normalize_opportunity_type,
    resolve_opportunity_type,
)


def test_normalize_opportunity_type_and_aliases():
    assert normalize_opportunity_type(None) == "bourse"
    assert normalize_opportunity_type("Bourses") == "bourse"
    assert normalize_opportunity_type("Ausbildung") == "formation"
    assert normalize_opportunity_type("offre d'emploi") == "emploi"
    assert normalize_opportunity_type("internship") == "stage"
    assert normalize_opportunity_type("séjour") == "sejour"
    assert normalize_opportunity_type("volontariat") == "ong"
    assert normalize_opportunity_type("inconnu", default="stage") == "stage"


def test_classify_and_resolve_opportunity_type():
    assert classify_opportunity_type("Bourse d'excellence Eiffel 2027") == "bourse"
    assert classify_opportunity_type("Stage marketing à Dakar") == "stage"
    assert classify_opportunity_type("Ausbildung mécanicien automobile") == "formation"
    assert classify_opportunity_type("Offre d'emploi : développeur Python CDI") == "emploi"
    assert classify_opportunity_type("Séjour linguistique en Allemagne") == "sejour"
    assert classify_opportunity_type("Volontariat ONG humanitaire") == "ong"
    assert classify_opportunity_type("Opportunité sans mot-clé", fallback="emploi") == "emploi"

    # auto => classification ; explicite => prioritaire.
    assert resolve_opportunity_type(
        "auto", title="Stage data analyst", fallback="emploi"
    ) == "stage"
    assert resolve_opportunity_type(
        "formation", title="Bourse d'excellence", fallback="emploi"
    ) == "formation"


def test_normalize_formation_meta_and_nature_inference():
    meta = normalize_formation_meta({
        "nature": "contrat de formation rémunéré",
        "remuneration": " 800 € / mois ",
        "duree": "3 ans",
        "inconnue": "à supprimer",
        "visa": "",
    })
    assert meta["nature"] == "contrat_formation_remunere"
    assert meta["remuneration"] == "800 € / mois"
    assert meta["duree"] == "3 ans"
    assert "inconnue" not in meta and "visa" not in meta

    assert normalize_formation_meta({"cout": "Formation gratuite"})["nature"] == "formation_gratuite"
    assert normalize_formation_meta({"cout": "1 500 € par an"})["nature"] == "formation_payante"
    assert normalize_formation_meta({"remuneration": "1 000 €/mois"})["nature"] == "contrat_formation_remunere"
    assert normalize_formation_meta({"nature": "formation_payante", "cout": "gratuit"})["nature"] == "formation_payante"
    assert normalize_formation_meta(None) == {}


def test_normalize_emploi_meta_types():
    meta = normalize_emploi_meta({
        "entreprise": "  Acme  ",
        "contrat": "CDI",
        "teletravail": "oui",
        "visaSponsorise": "non",
        "postesDisponibles": "3 postes",
        "salaire": "",
        "inconnue": "x",
    })
    assert meta["entreprise"] == "Acme"
    assert meta["teletravail"] is True
    assert meta["visaSponsorise"] is False
    assert meta["postesDisponibles"] == 3
    assert "salaire" not in meta and "inconnue" not in meta
    assert normalize_emploi_meta("invalide") == {}


def test_extract_continent():
    assert extract_continent("France") == "Europe"
    assert extract_continent("Bénin") == "Afrique"
    assert extract_continent("Canada") == "Amérique du Nord"
    assert extract_continent("Brésil") == "Amérique du Sud"
    assert extract_continent("Japon") == "Asie"
    assert extract_continent("Australie") == "Océanie"
    assert extract_continent("International") is None
    assert extract_continent(None) is None


def test_defaults_by_opportunity_type():
    assert default_type_financement("emploi") == "Non financé"
    assert default_type_financement("formation", {"nature": "contrat_formation_remunere"}) == "Partiellement financé"
    assert default_type_financement("formation", {"nature": "formation_payante"}) == "Non financé"
    assert default_type_financement("bourse") == "Entièrement financé"
    assert default_niveau_etudes("formation") == ["Tous niveaux"]
    assert default_niveau_etudes("emploi") == ["Tous niveaux"]
    assert default_niveau_etudes("bourse") == ["Master"]
