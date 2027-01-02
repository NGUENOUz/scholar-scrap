"""
Module opportunities.py
-----------------------
Types d'opportunités multi-types (bourse, formation, emploi, stage, séjour, ONG),
classification automatique par mots-clés, normalisation des métadonnées
``formation_meta`` / ``emploi_meta`` et déduction du continent.

Toutes les fonctions sont rétrocompatibles : le type par défaut reste ``bourse``.
"""

import re
import unicodedata
from typing import Any, Dict, Optional

DEFAULT_OPPORTUNITY_TYPE = "bourse"

OPPORTUNITY_TYPES = (
    "bourse",
    "formation",
    "emploi",
    "stage",
    "sejour",
    "ong",
)

# Synonymes acceptés dans la configuration YAML ou les réponses IA.
_OPPORTUNITY_TYPE_ALIASES = {
    "bourse": "bourse",
    "bourses": "bourse",
    "scholarship": "bourse",
    "scholarships": "bourse",
    "formation": "formation",
    "formations": "formation",
    "ausbildung": "formation",
    "alternance": "formation",
    "apprentissage": "formation",
    "training": "formation",
    "emploi": "emploi",
    "emplois": "emploi",
    "job": "emploi",
    "jobs": "emploi",
    "offre d'emploi": "emploi",
    "offre d emploi": "emploi",
    "stage": "stage",
    "stages": "stage",
    "internship": "stage",
    "internships": "stage",
    "sejour": "sejour",
    "sejours": "sejour",
    "séjour": "sejour",
    "séjours": "sejour",
    "ong": "ong",
    "volontariat": "ong",
    "volunteering": "ong",
}

FORMATION_NATURES = (
    "contrat_formation_remunere",
    "formation_non_remuneree",
    "formation_payante",
    "formation_gratuite",
)

FORMATION_META_FIELDS = (
    "nature",
    "remuneration",
    "cout",
    "duree",
    "langueRequise",
    "diplomeVise",
    "reconnaissance",
    "dateDebut",
    "visa",
    "ville",
    "postesDisponibles",
)

EMPLOI_META_FIELDS = (
    "entreprise",
    "contrat",
    "salaire",
    "ville",
    "teletravail",
    "visaSponsorise",
    "secteur",
    "experienceRequise",
    "langueRequise",
    "dateDebut",
    "postesDisponibles",
    "emailCandidature",
    "objetCandidature",
)


def _fold(text: Any) -> str:
    """Minuscule sans accents pour les comparaisons par mots-clés."""
    if text is None:
        return ""
    raw = str(text).lower()
    normalized = unicodedata.normalize("NFKD", raw)
    folded = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return " ".join(folded.split())


def normalize_opportunity_type(value: Any, default: str = DEFAULT_OPPORTUNITY_TYPE) -> str:
    """Normalise un type d'opportunité vers l'une des six valeurs canoniques."""
    folded = _fold(value)
    if folded in _OPPORTUNITY_TYPE_ALIASES:
        return _OPPORTUNITY_TYPE_ALIASES[folded]
    fallback = _OPPORTUNITY_TYPE_ALIASES.get(_fold(default), DEFAULT_OPPORTUNITY_TYPE)
    return fallback


# Ordre volontaire : les types les plus spécifiques d'abord.
_CLASSIFICATION_PATTERNS = (
    ("stage", (
        r"\bstage\b", r"\bstages\b", r"\bstagiaire\b", r"\binternship\b",
        r"\bintern\b", r"\btraineeship\b", r"\bpraktikum\b",
    )),
    ("ong", (
        r"\bong\b", r"\bvolontariat\b", r"\bbenevolat\b", r"\bvolunteer\b",
        r"\bvolunteering\b", r"\bhumanitaire\b", r"\bhumanitarian\b",
        r"\bservice civique\b", r"\bpeace corps\b",
    )),
    ("sejour", (
        r"\bsejour\b", r"\bsejours\b", r"\bsejour linguistique\b",
        r"\bsummer school\b", r"\bwinter school\b", r"\bexchange program\b",
        r"\bprogramme d echange\b", r"\bvisiting program\b", r"\bcolonie\b",
    )),
    ("bourse", (
        r"\bbourse\b", r"\bbourses\b", r"\bscholarship\b", r"\bscholarships\b",
        r"\bbursary\b", r"\bgrant\b", r"\bfunding\b",
        r"\bfinancement\b", r"\bfellowship\b",
    )),
    ("formation", (
        r"\bformation\b", r"\bformations\b", r"\bausbildung\b",
        r"\balternance\b", r"\bapprentissage\b", r"\bapprenti\b",
        r"\bbootcamp\b", r"\bcertifiante\b", r"\bprofessionnalisation\b",
        r"\bvocational training\b", r"\bapprenticeship\b",
    )),
    ("emploi", (
        r"\bemploi\b", r"\bemplois\b", r"\bposte\b", r"\bpostes\b",
        r"\brecrute\b", r"\brecrutement\b", r"\brecrutons\b", r"\brecruteur\b",
        r"\bcdi\b", r"\bcdd\b", r"\bjob\b", r"\bjobs\b", r"\bhiring\b",
        r"\bvacancy\b", r"\btemps plein\b", r"\bfull time\b",
        r"\bfull-time\b", r"\bfreelance\b", r"\bcarriere\b", r"\bcarrieres\b",
    )),
)


def classify_opportunity_type(*texts: Any, fallback: str = DEFAULT_OPPORTUNITY_TYPE) -> str:
    """
    Classe une opportunité en détectant des mots-clés dans les textes fournis.
    Retourne ``fallback`` si aucun signal fiable n'est trouvé.
    """
    blob = _fold(" ".join(str(t) for t in texts if t))
    if not blob:
        return normalize_opportunity_type(fallback)

    for opportunity_type, patterns in _CLASSIFICATION_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, blob):
                return opportunity_type
    return normalize_opportunity_type(fallback)


def resolve_opportunity_type(
    configured_type: Any,
    title: str = "",
    snippet: str = "",
    source_details: str = "",
    fallback: Any = DEFAULT_OPPORTUNITY_TYPE,
) -> str:
    """
    Résout le type final d'une opportunité.
    - ``auto`` (ou valeur vide) déclenche la classification par mots-clés.
    - Une valeur explicite est normalisée et prioritaire.
    """
    configured = _fold(configured_type)
    if configured and configured != "auto":
        return normalize_opportunity_type(configured, default=fallback)

    return classify_opportunity_type(
        title, snippet, source_details, fallback=normalize_opportunity_type(fallback)
    )


def _coerce_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        folded = _fold(value)
        if folded in ("non precise", "non précisé", "inconnu", "n/a", "na", "non renseigne"):
            return None
        if folded in ("oui", "yes", "true", "1", "vrai"):
            return True
        if folded in ("non", "no", "false", "0", "faux", "aucun"):
            return False
        if any(k in folded for k in ("oui", "true", "remote", "teletravail", "hybride", "partiel")):
            return True
        if any(k in folded for k in ("non", "aucun", "presentiel", "sur site")):
            return False
    return None


def _clean_text(value: Any) -> Optional[str]:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = " ".join(str(value).split())
    if not text or text.lower() in ("n/a", "na", "none", "null", "non precise", "non précisé", "inconnu"):
        return None
    return text


def _normalize_formation_nature(value: Any) -> Optional[str]:
    if not value:
        return None
    raw = str(value).strip()
    if raw in FORMATION_NATURES:
        return raw
    folded = _fold(raw).replace("-", " ")
    if any(k in folded for k in ("contrat", "alternance", "apprentissage", "remunere", "remuneree")):
        if "non remuner" not in folded and "pas remuner" not in folded:
            return "contrat_formation_remunere"
    if "gratuit" in folded or folded in ("free", "gratuit"):
        return "formation_gratuite"
    if "payant" in folded or "frais" in folded or "cout" in folded:
        return "formation_payante"
    if "non remuner" in folded or "pas remuner" in folded or "benevole" in folded:
        return "formation_non_remuneree"
    return None


def _infer_formation_nature(meta: Dict[str, Any]) -> Optional[str]:
    remuneration = _fold(meta.get("remuneration"))
    if remuneration:
        if any(
            k in remuneration
            for k in ("non remuner", "pas remuner", "aucune", "benevole", "non paye", "non indemnise")
        ):
            return "formation_non_remuneree"
        if re.search(r"[1-9]\d*", remuneration) or "remunere" in remuneration or "indemn" in remuneration:
            return "contrat_formation_remunere"

    cout = _fold(meta.get("cout"))
    if cout:
        if any(k in cout for k in ("gratuit", "aucun frais", "sans frais", "free", "0 e", "0 euro", "gratuit")):
            return "formation_gratuite"
        if any(ch.isdigit() for ch in cout) or any(k in cout for k in ("payant", "frais", "euro", "eur")):
            return "formation_payante"
    return None


def normalize_formation_meta(meta: Any) -> Dict[str, Any]:
    """
    Normalise ``formation_meta`` en ne conservant que les clés connues et
    en inférant ``nature`` lorsque les champs remuneration/cout le permettent.
    """
    if not isinstance(meta, dict):
        return {}

    normalized: Dict[str, Any] = {}
    for field in FORMATION_META_FIELDS:
        if field == "nature":
            continue
        value = _clean_text(meta.get(field))
        if value is not None:
            normalized[field] = value

    nature = _normalize_formation_nature(meta.get("nature")) or _infer_formation_nature(normalized)
    if nature:
        normalized["nature"] = nature

    # Ordre des clés stable pour faciliter la lecture/les tests.
    return {key: normalized[key] for key in FORMATION_META_FIELDS if key in normalized}


def normalize_emploi_meta(meta: Any) -> Dict[str, Any]:
    """Normalise ``emploi_meta`` (textes nettoyés, booléens et entier typés)."""
    if not isinstance(meta, dict):
        return {}

    normalized: Dict[str, Any] = {}
    for field in EMPLOI_META_FIELDS:
        value = meta.get(field)
        if field in ("teletravail", "visaSponsorise"):
            coerced = _coerce_bool(value)
            if coerced is not None:
                normalized[field] = coerced
        elif field == "postesDisponibles":
            if isinstance(value, bool):
                continue
            if isinstance(value, int):
                if value > 0:
                    normalized[field] = value
            elif isinstance(value, float) and value.is_integer() and value > 0:
                normalized[field] = int(value)
            elif isinstance(value, str):
                match = re.search(r"\d+", value)
                if match and int(match.group(0)) > 0:
                    normalized[field] = int(match.group(0))
        else:
            cleaned = _clean_text(value)
            if cleaned is not None:
                normalized[field] = cleaned

    return {key: normalized[key] for key in EMPLOI_META_FIELDS if key in normalized}


# Continent déduit du pays (clés en minuscules sans accents).
_CONTINENT_MAP = {
    "afrique": "Afrique",
    "europe": "Europe",
    "amerique du nord": "Amérique du Nord",
    "amerique du sud": "Amérique du Sud",
    "asie": "Asie",
    "oceanie": "Océanie",
}

_COUNTRY_CONTINENT = {}


def _register_continent(continent: str, countries: str) -> None:
    for country in countries.split("|"):
        key = _fold(country)
        if key:
            _COUNTRY_CONTINENT[key] = continent


_register_continent("Afrique", (
    "Afrique du Sud|Côte d'Ivoire|Maroc|Bénin|Burkina Faso|Ghana|Kenya|Maurice|"
    "Nigeria|Ouganda|Rwanda|Sénégal|Togo|Égypte|Tunisie|Algérie|Cameroun|Gabon|"
    "Congo|République démocratique du Congo|RDC|Madagascar|Mali|Niger|Guinée|"
    "Tchad|République centrafricaine|Éthiopie|Tanzanie|Zambie|Zimbabwe|Mozambique|"
    "Namibie|Botswana|Malawi|Liberia|Sierra Leone|Gambie|Cap-Vert|Mauritanie|"
    "Libye|Soudan|Soudan du Sud|Somalie|Érythrée|Djibouti|Comores|Seychelles"
))
_register_continent("Europe", (
    "France|Royaume-Uni|Pays-Bas|Suisse|Allemagne|Italie|Espagne|Belgique|Finlande|"
    "Roumanie|Slovaquie|Autriche|Bulgarie|Danemark|Irlande|Portugal|Suède|Tchéquie|"
    "République tchèque|Russie|Grèce|Hongrie|Pologne|Croatie|Serbie|Slovénie|"
    "Lituanie|Lettonie|Estonie|Islande|Norvège|Luxembourg|Malte|Chypre|Ukraine|"
    "Biélorussie|Albanie|Bosnie-Herzégovine|Macédoine du Nord|Monténégro|Moldavie|"
    "Kosovo"
))
_register_continent("Amérique du Nord", (
    "États-Unis|Canada|Mexique|Cuba|Haïti|République dominicaine|Costa Rica|Panama|"
    "Guatemala|Honduras|Salvador|Nicaragua|Jamaïque|Trinité-et-Tobago|Bahamas|Belize"
))
_register_continent("Amérique du Sud", (
    "Brésil|Colombie|Argentine|Chili|Pérou|Équateur|Bolivie|Paraguay|Uruguay|"
    "Venezuela|Guyana|Suriname"
))
_register_continent("Asie", (
    "Arabie saoudite|Chine|Japon|Corée du Sud|Turquie|Oman|Singapour|Malaisie|"
    "Pakistan|Qatar|Inde|Vietnam|Indonésie|Philippines|Bangladesh|Népal|Sri Lanka|"
    "Cambodge|Laos|Myanmar|Mongolie|Kazakhstan|Ouzbékistan|Émirats arabes unis|"
    "Israël|Jordanie|Liban|Irak|Iran|Syrie|Yémen|Koweït|Bahreïn|Thaïlande|"
    "Taïwan|Hong Kong|Macao|Corée du Nord|Afghanistan|Bhoutan|Maldives|Brunei|"
    "Timor oriental"
))
_register_continent("Océanie", (
    "Australie|Nouvelle-Zélande|Fidji|Papouasie-Nouvelle-Guinée|Samoa|Tonga|"
    "Vanuatu|Îles Salomon|Kiribati|Tuvalu|Nauru|Palaos|Marshall|Micronésie"
))


def extract_continent(country: Optional[str]) -> Optional[str]:
    """Déduit le continent d'un pays (ou d'une valeur déjà continentale)."""
    if not country:
        return None
    folded = _fold(country)
    if folded in ("international", "tous les pays", "monde", "global", "non precise"):
        return None
    if folded in _CONTINENT_MAP:
        return _CONTINENT_MAP[folded]
    if folded in _COUNTRY_CONTINENT:
        return _COUNTRY_CONTINENT[folded]
    # Tolère des libellés composites du type « France / Belgique » en prenant le premier pays reconnu.
    for key, continent in _COUNTRY_CONTINENT.items():
        if re.search(rf"\b{re.escape(key)}\b", folded):
            return continent
    return None


def default_type_financement(opportunity_type: Any, formation_meta: Optional[Dict[str, Any]] = None) -> str:
    """Valeur de financement par défaut selon le type d'opportunité."""
    opp_type = normalize_opportunity_type(opportunity_type)
    if opp_type == "formation":
        nature = (formation_meta or {}).get("nature")
        return "Partiellement financé" if nature == "contrat_formation_remunere" else "Non financé"
    if opp_type == "emploi":
        return "Non financé"
    return "Entièrement financé"


def default_niveau_etudes(opportunity_type: Any) -> list:
    """Niveau d'études par défaut selon le type d'opportunité."""
    opp_type = normalize_opportunity_type(opportunity_type)
    if opp_type in ("formation", "emploi"):
        return ["Tous niveaux"]
    return ["Master"]
