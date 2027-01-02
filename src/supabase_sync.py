"""
Module supabase_sync.py
-----------------------
Gestionnaire d'importation des nouvelles bourses dans Supabase (DrenoLearn).
Insère chaque nouvelle opportunité avec le statut brouillon (is_active = False)
afin que l'administrateur n'ait plus qu'à vérifier et publier en un clic.
"""

import os
import re
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from supabase import create_client, Client

from src.models import ScholarshipCandidate
from src.dedup import clean_title
from src.sources import parse_date_safely
from src.opportunities import (
    default_niveau_etudes,
    default_type_financement,
    extract_continent,
    normalize_emploi_meta,
    normalize_formation_meta,
    normalize_opportunity_type,
)

logger = logging.getLogger("SupabaseSync")

# Détection heuristique de pays courants (FR + EN, le pays explicitement étiqueté est prioritaire)
COUNTRIES_MAP = {
    "afrique du sud": "Afrique du Sud", "south africa": "Afrique du Sud",
    "algérie": "Algérie", "algerie": "Algérie", "algeria": "Algérie",
    "côte d'ivoire": "Côte d'Ivoire", "cote d'ivoire": "Côte d'Ivoire", "ivory coast": "Côte d'Ivoire", "ivoirien": "Côte d'Ivoire",
    "arabie saoudite": "Arabie saoudite", "saudi arabia": "Arabie saoudite",
    "émirats arabes unis": "Émirats arabes unis", "emirats arabes unis": "Émirats arabes unis", "united arab emirates": "Émirats arabes unis", "uae": "Émirats arabes unis",
    "états-unis": "États-Unis", "etats-unis": "États-Unis", "united states": "États-Unis", "usa": "États-Unis", "u.s.a": "États-Unis",
    "américain": "États-Unis", "americain": "États-Unis",
    "royaume-uni": "Royaume-Uni", "royaume uni": "Royaume-Uni", "united kingdom": "Royaume-Uni", "angleterre": "Royaume-Uni", "england": "Royaume-Uni", "scotland": "Royaume-Uni", "écosse": "Royaume-Uni", "britannique": "Royaume-Uni", "british": "Royaume-Uni", "uk": "Royaume-Uni",
    "pays-bas": "Pays-Bas", "pays bas": "Pays-Bas", "netherlands": "Pays-Bas", "holland": "Pays-Bas", "hollande": "Pays-Bas", "dutch": "Pays-Bas",
    "nouvelle-zélande": "Nouvelle-Zélande", "nouvelle-zelande": "Nouvelle-Zélande", "new zealand": "Nouvelle-Zélande",
    "france": "France", "français": "France", "francais": "France",
    "suisse": "Suisse", "switzerland": "Suisse", "swiss": "Suisse",
    "canada": "Canada", "canadien": "Canada", "canadian": "Canada", "québec": "Canada", "quebec": "Canada",
    "allemagne": "Allemagne", "allemand": "Allemagne", "deutschland": "Allemagne",
    "germany": "Allemagne", "german": "Allemagne", "ausbildung": "Allemagne", "berufsausbildung": "Allemagne", "daad": "Allemagne",
    "chine": "Chine", "chinois": "Chine", "china": "Chine", "chinese": "Chine",
    "japon": "Japon", "japonais": "Japon", "japan": "Japon", "japanese": "Japon", "mext": "Japon",
    "corée du sud": "Corée du Sud", "coree du sud": "Corée du Sud", "corée": "Corée du Sud", "coree": "Corée du Sud", "south korea": "Corée du Sud", "korea": "Corée du Sud", "korean": "Corée du Sud",
    "turquie": "Turquie", "turc": "Turquie", "turkey": "Turquie", "türkiye": "Turquie", "turkiye": "Turquie",
    "italie": "Italie", "italien": "Italie", "italy": "Italie", "italian": "Italie",
    "espagne": "Espagne", "espagnol": "Espagne", "spain": "Espagne", "spanish": "Espagne",
    "belgique": "Belgique", "belge": "Belgique", "belgium": "Belgique", "belgian": "Belgique",
    "luxembourg": "Luxembourg",
    "finlande": "Finlande", "finlandais": "Finlande", "finland": "Finlande", "finnish": "Finlande",
    "norvège": "Norvège", "norvege": "Norvège", "norway": "Norvège", "norwegian": "Norvège",
    "pologne": "Pologne", "poland": "Pologne", "polish": "Pologne",
    "hongrie": "Hongrie", "hungary": "Hongrie", "hungarian": "Hongrie", "stipendium hungaricum": "Hongrie",
    "grèce": "Grèce", "grece": "Grèce", "greece": "Grèce",
    "roumanie": "Roumanie", "roumain": "Roumanie", "romania": "Roumanie",
    "maroc": "Maroc", "marocain": "Maroc", "morocco": "Maroc",
    "tunisie": "Tunisie", "tunisien": "Tunisie", "tunisia": "Tunisie",
    "slovaquie": "Slovaquie", "slovakia": "Slovaquie",
    "autriche": "Autriche", "autrichien": "Autriche", "austria": "Autriche", "austrian": "Autriche",
    "oman": "Oman",
    "singapour": "Singapour", "singapore": "Singapour",
    "malaisie": "Malaisie", "malaysia": "Malaisie",
    "indonésie": "Indonésie", "indonesie": "Indonésie", "indonesia": "Indonésie",
    "taïwan": "Taïwan", "taiwan": "Taïwan",
    "hong kong": "Hong Kong",
    "australie": "Australie", "australien": "Australie", "australia": "Australie", "australian": "Australie",
    "bénin": "Bénin", "benin": "Bénin", "béninois": "Bénin", "beninois": "Bénin",
    "cameroun": "Cameroun", "cameroon": "Cameroun", "camerounais": "Cameroun",
    "brésil": "Brésil", "bresil": "Brésil", "brazil": "Brésil",
    "mexique": "Mexique", "mexico": "Mexique",
    "argentine": "Argentine", "argentina": "Argentine",
    "chili": "Chili", "chile": "Chili",
    "bulgarie": "Bulgarie", "bulgaria": "Bulgarie",
    "burkina faso": "Burkina Faso", "burkina": "Burkina Faso",
    "mali": "Mali", "malien": "Mali",
    "niger": "Niger",
    "tchad": "Tchad", "chad": "Tchad",
    "gabon": "Gabon", "gabonais": "Gabon",
    "congo": "République du Congo", "rdc": "RD Congo", "république démocratique du congo": "RD Congo", "democratic republic of the congo": "RD Congo",
    "madagascar": "Madagascar",
    "éthiopie": "Éthiopie", "ethiopie": "Éthiopie", "ethiopia": "Éthiopie",
    "tanzanie": "Tanzanie", "tanzania": "Tanzanie",
    "colombie": "Colombie", "colombia": "Colombie",
    "danemark": "Danemark", "denmark": "Danemark", "danish": "Danemark",
    "ghana": "Ghana", "ghanéen": "Ghana", "ghanaian": "Ghana",
    "irlande": "Irlande", "irlandais": "Irlande", "ireland": "Irlande", "irish": "Irlande",
    "kenya": "Kenya", "kénya": "Kenya", "kenyan": "Kenya",
    "maurice": "Maurice", "mauricien": "Maurice", "mauritius": "Maurice",
    "nigeria": "Nigeria", "nigérian": "Nigeria", "nigerian": "Nigeria",
    "ouganda": "Ouganda", "uganda": "Ouganda",
    "pakistan": "Pakistan", "pakistanais": "Pakistan",
    "portugal": "Portugal", "portugais": "Portugal", "portuguese": "Portugal",
    "qatar": "Qatar",
    "russie": "Russie", "russe": "Russie", "russia": "Russie", "russian": "Russie",
    "rwanda": "Rwanda", "rwandais": "Rwanda",
    "sénégal": "Sénégal", "senegal": "Sénégal", "sénégalais": "Sénégal", "senegalese": "Sénégal",
    "suède": "Suède", "suede": "Suède", "suédois": "Suède", "sweden": "Suède", "swedish": "Suède",
    "tchéquie": "Tchéquie", "republique tcheque": "Tchéquie", "république tchèque": "Tchéquie", "czech republic": "Tchéquie", "czechia": "Tchéquie",
    "thaïlande": "Thaïlande", "thailande": "Thaïlande", "thailand": "Thaïlande",
    "togo": "Togo", "togolais": "Togo",
    "égypte": "Égypte", "egypte": "Égypte", "egypt": "Égypte",
    "inde": "Inde", "indien": "Inde", "india": "Inde",
    "vietnam": "Vietnam",
    "estonie": "Estonie", "estonia": "Estonie",
    "islande": "Islande", "iceland": "Islande",
    "malte": "Malte", "malta": "Malte",
    "chypre": "Chypre", "cyprus": "Chypre",
}

CITY_TO_COUNTRY = {
    "paris": "France", "lyon": "France", "marseille": "France", "toulouse": "France", "bordeaux": "France", "strasbourg": "France", "lille": "France",
    "berlin": "Allemagne", "munich": "Allemagne", "münchen": "Allemagne", "hamburg": "Allemagne", "hambourg": "Allemagne", "frankfurt": "Allemagne", "francfort": "Allemagne", "stuttgart": "Allemagne", "cologne": "Allemagne", "köln": "Allemagne", "heidelberg": "Allemagne", "bonn": "Allemagne", "dresden": "Allemagne", "leipzig": "Allemagne",
    "zurich": "Suisse", "zürich": "Suisse", "genève": "Suisse", "geneve": "Suisse", "geneva": "Suisse", "lausanne": "Suisse", "berne": "Suisse", "bâle": "Suisse", "basel": "Suisse",
    "bruxelles": "Belgique", "brussels": "Belgique", "liège": "Belgique", "louvain": "Belgique", "gand": "Belgique", "ghent": "Belgique", "anvers": "Belgique",
    "london": "Royaume-Uni", "londres": "Royaume-Uni", "oxford": "Royaume-Uni", "cambridge": "Royaume-Uni", "manchester": "Royaume-Uni", "edinburgh": "Royaume-Uni", "édimbourg": "Royaume-Uni", "glasgow": "Royaume-Uni",
    "toronto": "Canada", "montréal": "Canada", "montreal": "Canada", "ottawa": "Canada", "vancouver": "Canada", "calgary": "Canada", "laval": "Canada",
    "new york": "États-Unis", "boston": "États-Unis", "washington": "États-Unis", "chicago": "États-Unis", "san francisco": "États-Unis", "los angeles": "États-Unis", "harvard": "États-Unis", "stanford": "États-Unis", "mit": "États-Unis", "yale": "États-Unis",
    "amsterdam": "Pays-Bas", "rotterdam": "Pays-Bas", "utrecht": "Pays-Bas", "delft": "Pays-Bas", "leiden": "Pays-Bas", "eindhoven": "Pays-Bas",
    "rome": "Italie", "roma": "Italie", "milan": "Italie", "milano": "Italie", "bologne": "Italie", "bologna": "Italie", "turin": "Italie", "padoue": "Italie", "padova": "Italie",
    "madrid": "Espagne", "barcelone": "Espagne", "barcelona": "Espagne", "valence": "Espagne", "séville": "Espagne",
    "vienne": "Autriche", "vienna": "Autriche", "wien": "Autriche",
    "stockholm": "Suède", "uppsala": "Suède", "lund": "Suède", "gothenburg": "Suède",
    "oslo": "Norvège", "bergen": "Norvège",
    "copenhague": "Danemark", "copenhagen": "Danemark", "aarhus": "Danemark",
    "helsinki": "Finlande",
    "dublin": "Irlande",
    "lisbonne": "Portugal", "lisbon": "Portugal", "porto": "Portugal",
    "budapest": "Hongrie",
    "varsovie": "Pologne", "warsaw": "Pologne", "cracovie": "Pologne",
    "prague": "Tchéquie",
    "tokyo": "Japon", "kyoto": "Japon", "osaka": "Japon",
    "séoul": "Corée du Sud", "seoul": "Corée du Sud", "busan": "Corée du Sud",
    "pékin": "Chine", "beijing": "Chine", "shanghai": "Chine", "shenzhen": "Chine",
    "sydney": "Australie", "melbourne": "Australie", "brisbane": "Australie", "canberra": "Australie",
    "auckland": "Nouvelle-Zélande", "wellington": "Nouvelle-Zélande",
    "dakar": "Sénégal", "thiès": "Sénégal", "saint-louis": "Sénégal",
    "abidjan": "Côte d'Ivoire", "yamoussoukro": "Côte d'Ivoire", "bouaké": "Côte d'Ivoire",
    "cotonou": "Bénin", "porto-novo": "Bénin", "parakou": "Bénin", "abomey-calavi": "Bénin",
    "yaoundé": "Cameroun", "yaounde": "Cameroun", "douala": "Cameroun", "bafoussam": "Cameroun", "garoua": "Cameroun",
    "lomé": "Togo", "lome": "Togo",
    "ouagadougou": "Burkina Faso", "bobo-dioulasso": "Burkina Faso",
    "bamako": "Mali",
    "niamey": "Niger",
    "n'djamena": "Tchad", "ndjamena": "Tchad",
    "libreville": "Gabon",
    "kinshasa": "RD Congo", "lubumbashi": "RD Congo",
    "brazzaville": "République du Congo", "pointe-noire": "République du Congo",
    "kigali": "Rwanda",
    "nairobi": "Kenya",
    "accra": "Ghana",
    "lagos": "Nigeria", "abuja": "Nigeria",
    "johannesburg": "Afrique du Sud", "cape town": "Afrique du Sud", "pretoria": "Afrique du Sud",
    "casablanca": "Maroc", "rabat": "Maroc", "marrakech": "Maroc",
    "tunis": "Tunisie",
    "alger": "Algérie",
    "doha": "Qatar",
    "dubaï": "Émirats arabes unis", "dubai": "Émirats arabes unis", "abu dhabi": "Émirats arabes unis",
    "riyad": "Arabie saoudite", "riyadh": "Arabie saoudite", "jeddah": "Arabie saoudite",
}

TLD_TO_COUNTRY = {
    ".de": "Allemagne", ".fr": "France", ".ch": "Suisse", ".be": "Belgique",
    ".uk": "Royaume-Uni", ".ca": "Canada", ".nl": "Pays-Bas", ".it": "Italie",
    ".es": "Espagne", ".se": "Suède", ".no": "Norvège", ".dk": "Danemark",
    ".fi": "Finlande", ".at": "Autriche", ".ie": "Irlande", ".pt": "Portugal",
    ".pl": "Pologne", ".hu": "Hongrie", ".cz": "Tchéquie", ".jp": "Japon",
    ".kr": "Corée du Sud", ".cn": "Chine", ".au": "Australie", ".nz": "Nouvelle-Zélande",
    ".sn": "Sénégal", ".ci": "Côte d'Ivoire", ".cm": "Cameroun", ".bj": "Bénin",
    ".tg": "Togo", ".bf": "Burkina Faso", ".ml": "Mali", ".ga": "Gabon",
    ".rw": "Rwanda", ".ke": "Kenya", ".gh": "Ghana", ".ng": "Nigeria",
    ".za": "Afrique du Sud", ".ma": "Maroc", ".tn": "Tunisie", ".dz": "Algérie",
    ".sg": "Singapour", ".my": "Malaisie", ".qa": "Qatar", ".ae": "Émirats arabes unis",
}

COUNTRY_LABEL_PATTERN = re.compile(
    r"pays\s+d[’']accueil\s*[:\-]\s*([A-Za-zÀ-ÿ'’\-. ]{3,40})",
    re.IGNORECASE
)


BASE_DETAIL_FIELDS = (
    "description", "montant", "type_financement", "niveau_etudes", "domaine_etudes",
    "criteres", "avantages", "couverture", "documents_requis", "processus", "filieres"
)

# Colonnes détaillées complètes (colonnes classiques + métadonnées jsonb).
DETAIL_FIELDS = BASE_DETAIL_FIELDS + ("formation_meta", "emploi_meta")

OPPORTUNITY_LABELS = {
    "bourse": "Bourse d'études",
    "formation": "Formation",
    "emploi": "Offre d'emploi",
    "stage": "Stage",
    "sejour": "Séjour",
    "ong": "Opportunité ONG",
}


def _detail_fields_for_type(opportunity_type: Any) -> tuple:
    """Champs détaillés pertinents pour le type d'opportunité (évite les faux incomplets)."""
    opp_type = normalize_opportunity_type(opportunity_type)
    if opp_type == "formation":
        return BASE_DETAIL_FIELDS + ("formation_meta",)
    if opp_type == "emploi":
        return BASE_DETAIL_FIELDS + ("emploi_meta",)
    return BASE_DETAIL_FIELDS


def _is_missing_detail(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        stripped = value.strip()
        return stripped == "" or stripped.lower().startswith("non précisé")
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def slugify(text: str) -> str:
    """Génère un slug propre pour l'URL de la bourse."""
    cleaned = clean_title(text)
    slug = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
    return slug[:80] if slug else "bourse-decouverte"


def normalize_country_name(value: Optional[str]) -> str:
    """Normalise un nom de pays (FR ou EN) vers le libellé français canonique."""
    if not value or not isinstance(value, str):
        return "International"
    clean = value.strip(" .,-–/")
    if not clean or clean.lower() in ("international", "monde", "worldwide", "global", "en ligne", "online", "remote", "non précisé", "null", "none"):
        return "International"
    lower = clean.lower()
    if lower in COUNTRIES_MAP:
        return COUNTRIES_MAP[lower]
    for key, country in COUNTRIES_MAP.items():
        if re.search(rf"\b{re.escape(key)}\b", lower):
            return country
    for city, country in CITY_TO_COUNTRY.items():
        if re.search(rf"\b{re.escape(city)}\b", lower):
            return country
    return clean


def extract_country(text: str, url: str = "") -> str:
    """
    Détecte le pays hôte :
    1) Libellé explicite « Pays d'accueil : ... »
    2) Noms de pays FR/EN dans le texte
    3) Villes / universités emblématiques
    4) Extension de domaine pays de l'URL officielle (.sn, .de, .ca, .ac.uk, etc.)
    """
    if text:
        label = COUNTRY_LABEL_PATTERN.search(text)
        if label:
            label_text = re.split(r"[,;(\-–/]", label.group(1))[0].strip(" .")
            label_lower = label_text.lower()
            for key, country in COUNTRIES_MAP.items():
                if re.search(rf"\b{re.escape(key)}\b", label_lower):
                    return country

        t_lower = text.lower()
        if "(m/w/d)" in t_lower or "(w/m/d)" in t_lower or "azubiyo" in t_lower or "ausbildung.de" in t_lower:
            return "Allemagne"
        for key, country in COUNTRIES_MAP.items():
            if re.search(rf"\b{re.escape(key)}\b", t_lower):
                return country
        for city, country in CITY_TO_COUNTRY.items():
            if re.search(rf"\b{re.escape(city)}\b", t_lower):
                return country

    if url and isinstance(url, str):
        u_lower = url.lower()
        # Extraire le hostname (ou domaine email après @)
        host = ""
        if u_lower.startswith("mailto:"):
            host = u_lower.split("@")[-1].split("?")[0]
        else:
            m = re.search(r"https?://([^/]+)", u_lower)
            if m:
                host = m.group(1).split(":")[0]
        if host:
            for tld, country in TLD_TO_COUNTRY.items():
                if host.endswith(tld):
                    return country

    return "International"


def extract_city(text: str) -> Optional[str]:
    """Extrait la ville si un code postal allemand (ex: 59075 Hamm) est présent."""
    if not text:
        return None
    m = re.search(r"\b\d{5}\s+([A-ZÄÖÜ][a-zäöüß-]+(?:\s+[A-ZÄÖÜ][a-zäöüß-]+)?)", text)
    if m:
        return m.group(1).strip()
    return None


def is_deadline_estimated(deadline_text: Optional[str]) -> bool:
    """
    Indique si la date limite n'a pas pu être trouvée avec certitude
    et nécessite une vérification manuelle par l'administrateur.
    """
    if not deadline_text:
        return True
    lower = deadline_text.lower()
    if re.search(r"(\d+)\s*jours?\s*restant", lower):
        return False
    return parse_date_safely(deadline_text) is None


def format_sql_date(deadline_text: Optional[str]) -> str:
    """
    Formate une date limite au format SQL YYYY-MM-DD.
    Respecte la contrainte NOT NULL de la table.
    """
    if deadline_text:
        # Cas 1 : "X jours restants"
        m_days = re.search(r"(\d+)\s*jours?\s*restant", deadline_text.lower())
        if m_days:
            days = int(m_days.group(1))
            target_date = datetime.now() + timedelta(days=days)
            return target_date.strftime("%Y-%m-%d")

        # Cas 2 : Date textuelle FR ou EN
        parsed = parse_date_safely(deadline_text)
        if parsed:
            return parsed.strftime("%Y-%m-%d")

    # Fallback par défaut : dans 90 jours
    fallback_date = datetime.now() + timedelta(days=90)
    return fallback_date.strftime("%Y-%m-%d")


class SupabaseBourseImporter:
    """Importateur de bourses en mode brouillon dans la table bourses de Supabase."""

    def __init__(self):
        self.supabase_url = os.getenv("SUPABASE_URL", "https://mlztlexcgdhgnnmkuioc.supabase.co")
        # Clé service role (requise pour contourner la RLS et insérer depuis le backend)
        self.service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
        self.client: Optional[Client] = None
        self._init_client()

    def _init_client(self):
        if self.supabase_url and self.service_key:
            try:
                self.client = create_client(self.supabase_url, self.service_key)
                logger.info("Connexion Supabase initialisée vers %s.", self.supabase_url)
            except Exception as e:
                logger.error("Erreur lors de l'initialisation du client Supabase : %s", e)

    def get_incomplete_drafts(self, limit: int = 20) -> list[Dict[str, Any]]:
        """Retourne au maximum ``limit`` brouillons ayant des champs de détail vides."""
        if not self.client:
            logger.warning("Supabase non connecté. Recherche des brouillons ignorée.")
            return []

        fields = ",".join((
            "id", "titre", "organisme", "pays", "date_limite", "lien_officiel",
            "is_active", "type_opportunite", *DETAIL_FIELDS
        ))
        try:
            response = self.client.table("bourses").select(fields).eq("is_active", False).limit(500).execute()
            rows = response.data or []
            incomplete = [
                row for row in rows
                if any(
                    _is_missing_detail(row.get(field))
                    for field in _detail_fields_for_type(row.get("type_opportunite"))
                )
            ]
            return incomplete[:max(0, limit)]
        except Exception as e:
            logger.error("Impossible de récupérer les brouillons incomplets : %s", e)
            return []

    def update_incomplete_draft(self, bourse_id: Any, enriched_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Remplit uniquement les champs encore vides d'un brouillon inactif."""
        if not self.client:
            return None

        try:
            current = self.client.table("bourses").select(
                ",".join(("id", "is_active", "type_opportunite", *DETAIL_FIELDS))
            ).eq("id", bourse_id).eq("is_active", False).limit(1).execute()
            if not current.data:
                return None

            row = current.data[0]
            relevant_fields = _detail_fields_for_type(row.get("type_opportunite"))
            payload: Dict[str, Any] = {}
            for field in relevant_fields:
                if field in ("formation_meta", "emploi_meta"):
                    incoming = enriched_data.get(field)
                    if not isinstance(incoming, dict) or not incoming:
                        continue
                    existing_meta = row.get(field) if isinstance(row.get(field), dict) else {}
                    merged = dict(existing_meta)
                    for key, value in incoming.items():
                        if not _is_missing_detail(value) and (
                            key not in merged or _is_missing_detail(merged.get(key))
                        ):
                            merged[key] = value
                    if merged and merged != existing_meta:
                        payload[field] = merged
                    continue

                if _is_missing_detail(row.get(field)) and field in enriched_data and not _is_missing_detail(enriched_data[field]):
                    payload[field] = enriched_data[field]

            if not payload:
                return None

            response = self.client.table("bourses").update(payload).eq("id", bourse_id).eq("is_active", False).execute()
            return response.data[0] if response.data else None
        except Exception as e:
            logger.error("Échec de mise à jour des détails du brouillon %s : %s", bourse_id, e)
            return None

    def fetch_all_scholarship_identifiers(self) -> Dict[str, Any]:
        """
        Récupère tous les identifiants de bourses (URLs officielles, slugs, titres)
        séparés par statut (publié vs brouillon) pour un dédoublonnage infaillible.
        """
        result = {
            "published_urls": set(),
            "draft_urls": set(),
            "published_slugs": set(),
            "draft_slugs": set(),
            "published_titles": [],
            "draft_titles": [],
        }
        if not self.client:
            return result

        try:
            fields = "id, titre, slug, lien_officiel, is_active"
            rows = []
            page_size = 1000
            offset = 0
            while True:
                response = (
                    self.client.table("bourses")
                    .select(fields)
                    .range(offset, offset + page_size - 1)
                    .execute()
                )
                batch = response.data or []
                if not batch:
                    break
                rows.extend(batch)
                if len(batch) < page_size:
                    break
                offset += page_size

            from src.dedup import normalize_url
            for r in rows:
                is_pub = bool(r.get("is_active"))
                url = normalize_url(r.get("lien_officiel") or "")
                slug = (r.get("slug") or "").strip()
                title = (r.get("titre") or "").strip()

                if url:
                    if is_pub:
                        result["published_urls"].add(url)
                    else:
                        result["draft_urls"].add(url)

                if slug:
                    if is_pub:
                        result["published_slugs"].add(slug)
                    else:
                        result["draft_slugs"].add(slug)

                if title:
                    if is_pub:
                        result["published_titles"].append(title)
                    else:
                        result["draft_titles"].append(title)

            # Charger aussi la corbeille / mémoire anti-retour (rejected_opportunities)
            # pour ne JAMAIS ré-insérer une opportunité supprimée par l'admin.
            try:
                now_iso = datetime.now().isoformat()
                rej_resp = (
                    self.client.table("rejected_opportunities")
                    .select("slug, lien_officiel, titre")
                    .gt("expires_at", now_iso)
                    .limit(5000)
                    .execute()
                )
                for rej in (rej_resp.data or []):
                    r_url = normalize_url(rej.get("lien_officiel") or "")
                    r_slug = (rej.get("slug") or "").strip()
                    r_title = (rej.get("titre") or "").strip()
                    if r_url:
                        result["draft_urls"].add(r_url)
                    if r_slug:
                        result["draft_slugs"].add(r_slug)
                    if r_title:
                        result["draft_titles"].append(r_title)
            except Exception:
                pass

            logger.info(
                "Supabase identifiants chargés : %d bourses publiées, %d brouillons.",
                len(result["published_titles"]),
                len(result["draft_titles"])
            )
        except Exception as e:
            logger.error("Erreur lors de la récupération des bourses Supabase pour dédoublonnage : %s", e)

        return result

    def insert_as_draft(
        self,
        candidate: ScholarshipCandidate,
        official_url: str,
        enriched_data: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Insère une bourse découverte directement dans public.bourses avec is_active = False (Brouillon).
        RÈGLES STRICTES :
        1. Ne JAMAIS écraser ou rétrograder une bourse déjà publiée (is_active = True).
        2. Si la bourse existe déjà en brouillon, met à jour uniquement les champs incomplets.
        3. Si la date limite est estimée/introuvable, signale clairement le besoin de saisie manuelle.
        """
        if not self.client:
            logger.warning("Supabase non connecté (SUPABASE_SERVICE_ROLE_KEY manquante). Import sauté.")
            return None

        # Récupération des champs IA ou valeurs par défaut
        enriched = enriched_data or {}
        opp_type = normalize_opportunity_type(candidate.opportunity_type)

        # Titre en français si fourni par l'enrichisseur IA, tout en gardant raw_slug pour le dédoublonnage
        raw_slug = slugify(candidate.title)
        final_title = (enriched.get("titre_fr") or "").strip() if isinstance(enriched.get("titre_fr"), str) else ""
        if not final_title or len(final_title) < 5:
            final_title = candidate.title
        base_slug = slugify(final_title)

        formation_meta = normalize_formation_meta(enriched.get("formation_meta")) if opp_type == "formation" else {}
        emploi_meta = normalize_emploi_meta(enriched.get("emploi_meta")) if opp_type == "emploi" else {}

        # Détection multi-signaux du pays d'accueil (évite "International" par défaut)
        pays = extract_country(
            " ".join(
                part for part in (
                    candidate.title,
                    final_title,
                    candidate.snippet,
                    candidate.source_details,
                    enriched.get("organisme"),
                    enriched.get("description"),
                    formation_meta.get("ville"),
                    emploi_meta.get("ville"),
                ) if isinstance(part, str) and part
            ),
            url=official_url or candidate.url or ""
        )
        if pays == "International" and enriched.get("pays_detecte"):
            ai_country = normalize_country_name(enriched.get("pays_detecte"))
            if ai_country != "International":
                pays = ai_country

        date_limite = format_sql_date(candidate.deadline)
        is_estimated = is_deadline_estimated(candidate.deadline)

        # Si aucun lien web officiel n'est trouvé mais qu'un email de candidature est détecté, l'utiliser en mailto:
        if not official_url and opp_type == "emploi":
            email_cand = emploi_meta.get("emailCandidature")
            if isinstance(email_cand, str) and "@" in email_cand:
                clean_email = email_cand.replace("mailto:", "").strip().lower()
                official_url = f"mailto:{clean_email}"
        elif official_url and official_url.lower().startswith("mailto:") and opp_type == "emploi":
            if not emploi_meta.get("emailCandidature"):
                emploi_meta["emailCandidature"] = official_url[7:].split("?")[0].strip().lower()

        # Extraire la ville si absente dans formation_meta
        if opp_type == "formation" and not formation_meta.get("ville"):
            detected_city = extract_city(" ".join(part for part in (candidate.title, candidate.snippet) if part))
            if detected_city:
                formation_meta["ville"] = detected_city

        # Cohérence dates : ne jamais placer date_limite après dateDebut
        date_debut = formation_meta.get("dateDebut") if opp_type == "formation" else None
        if isinstance(date_debut, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_debut):
            if date_limite > date_debut:
                date_limite = date_debut

        organisme = enriched.get("organisme") or (
            candidate.domain_type if candidate.domain_type != "Autre" else "Organisme Officiel"
        )
        label = OPPORTUNITY_LABELS.get(opp_type, "Opportunité")
        description_text = enriched.get("description") or candidate.snippet or (
            f"{label} '{candidate.title}' découverte automatiquement. "
            "En attente de relecture et de finalisation par l'administrateur."
        )

        # Si la date limite n'a pas pu être trouvée avec certitude, avertir visiblement
        if is_estimated:
            description_text = f"⚠️ [DATE LIMITE À RENSEIGNER MANUELLEMENT]\n\n{description_text}"

        default_financement = default_type_financement(opp_type, formation_meta)
        default_niveau = default_niveau_etudes(opp_type)
        if opp_type in ("formation", "emploi"):
            type_financement = default_financement
        else:
            type_financement = enriched.get("type_financement") or default_financement

        payload = {
            "slug": base_slug,
            "titre": final_title,
            "organisme": organisme,
            "pays": pays,
            "continent": extract_continent(pays),
            "region": enriched.get("region") or formation_meta.get("ville") or emploi_meta.get("ville") or None,
            "description": description_text,
            "montant": enriched.get("montant", ""),
            "type_financement": type_financement,
            "niveau_etudes": enriched.get("niveau_etudes") or default_niveau,
            "domaine_etudes": enriched.get("domaine_etudes", ["Toutes filières"]),
            "criteres": enriched.get("criteres", []),
            "avantages": enriched.get("avantages", []),
            "couverture": enriched.get("couverture", []),
            "documents_requis": enriched.get("documents_requis", []),
            "processus": enriched.get("processus", []),
            "filieres": enriched.get("filieres", []),
            "date_limite": date_limite,
            "lien_officiel": official_url,
            "type_opportunite": opp_type,
            "is_active": False  # BROUILLON (en attente de validation)
        }
        if opp_type == "formation":
            payload["formation_meta"] = formation_meta or None
        elif opp_type == "emploi":
            payload["emploi_meta"] = emploi_meta or None

        try:
            # 0. Vérifier la mémoire anti-retour (corbeille / rejetées par l'admin)
            try:
                now_iso = datetime.now().isoformat()
                slugs_to_check = list({s for s in (base_slug, raw_slug) if s})
                rej = (
                    self.client.table("rejected_opportunities")
                    .select("id")
                    .in_("slug", slugs_to_check)
                    .gt("expires_at", now_iso)
                    .limit(1)
                    .execute()
                )
                if not rej.data and official_url:
                    rej = (
                        self.client.table("rejected_opportunities")
                        .select("id")
                        .eq("lien_officiel", official_url)
                        .gt("expires_at", now_iso)
                        .limit(1)
                        .execute()
                    )
                if rej.data:
                    logger.info("Opportunité '%s' présente en corbeille / rejetée. Insertion ignorée.", candidate.title)
                    return None
            except Exception:
                pass

            # 1. Vérifier si existant par slug (inclut aussi les offres en corbeille deleted_at != null)
            slugs_to_check = list({s for s in (base_slug, raw_slug) if s})
            existing = self.client.table("bourses").select("id, is_active, titre, deleted_at").in_("slug", slugs_to_check).execute()
            # 2. Si non trouvé par slug, vérifier par lien officiel
            if not existing.data and official_url:
                existing = self.client.table("bourses").select("id, is_active, titre, deleted_at").eq("lien_officiel", official_url).execute()

            if existing.data:
                existing_row = existing.data[0]
                bourse_id = existing_row["id"]
                if existing_row.get("deleted_at"):
                    logger.info("Opportunité '%s' dans la corbeille (ID: %s). Insertion ignorée.", candidate.title, bourse_id)
                    return None
                # SÉCURITÉ ABSOLUE : Si déjà active/publiée, interdiction formelle d'y toucher !
                if existing_row.get("is_active"):
                    logger.info("Bourse '%s' déjà PUBLIÉE sur DrenoLearn (ID: %s). Insertion ignorée.", candidate.title, bourse_id)
                    return None

                # Si déjà présente en brouillon, compléter uniquement les champs manquants
                logger.info("Bourse '%s' déjà présente en brouillon (ID: %s). Complétion des champs vides.", candidate.title, bourse_id)
                return self.update_incomplete_draft(bourse_id, enriched)

            # 3. Insertion nouvelle bourse en brouillon
            res = self.client.table("bourses").insert(payload).execute()
            if res.data:
                inserted = res.data[0]
                logger.info("Bourse insérée en brouillon sur DrenoLearn (ID: %s, Slug: %s)", inserted.get("id"), payload["slug"])
                return inserted
        except Exception as e:
            logger.error("Échec de l'insertion en brouillon pour '%s' : %s", candidate.title, e)

        return None
