"""
Module ai_enricher.py
---------------------
Enrichit les nouvelles bourses candidates via l'API Google Gemini.
RÈGLE D'OR :
- Les données vérifiées par le scraper (Titre, Vrai Lien Officiel, Pays d'accueil, Date limite)
  sont STRICTEMENT VERROUILLÉES et ne sont JAMAIS modifiées par l'IA.
- L'IA n'intervient que pour compléter avec pertinence les champs détaillés :
  organisme exact, montant, description complète, critères, avantages, couverture,
  documents requis, processus et filières.
"""

import os
import json
import re
import logging
from typing import Dict, Any, Optional
from google import genai
from google.genai import types

from src.opportunities import (
    normalize_emploi_meta,
    normalize_formation_meta,
    normalize_opportunity_type,
)

logger = logging.getLogger("AIEnricher")

ALLOWED_FINANCEMENT = ["Entièrement financé", "Partiellement financé", "Non financé"]
ALLOWED_NIVEAUX = ["Licence", "Master", "Doctorat", "Tous niveaux"]
GEMINI_TIMEOUT_MS = 20_000


class AIEnricher:
    """Enrichisseur de fiches de bourses via Gemini."""

    def __init__(self):
        # Charger toutes les clés API Gemini disponibles pour bascule automatique
        self.api_keys = []
        for key_name in ["GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY_BACKUP"]:
            val = os.getenv(key_name)
            if val and val.strip() and val.strip() not in self.api_keys:
                self.api_keys.append(val.strip())

        self.clients: list[genai.Client] = []
        for idx, key in enumerate(self.api_keys, 1):
            try:
                c = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(
                        timeout=GEMINI_TIMEOUT_MS,
                        retry_options=types.HttpRetryOptions(attempts=1)
                    )
                )
                self.clients.append(c)
            except Exception as e:
                logger.error("Erreur d'initialisation de la clé Gemini #%d : %s", idx, e)

        self.client: Optional[genai.Client] = self.clients[0] if self.clients else None
        self.is_quota_exhausted: bool = False
        self.last_failure_reason: Optional[str] = None

        if self.clients:
            logger.info("Module AI Enricher initialisé avec %d clé(s) API Gemini configurée(s).", len(self.clients))
        else:
            logger.warning("Aucune clé GEMINI_API_KEY trouvée. L'enrichissement IA sera désactivé.")

    def enrich(
        self,
        title: str,
        official_link: str,
        country: str,
        deadline: str,
        scraped_context: str = "",
        model_names: Optional[list[str]] = None,
        opportunity_type: str = "bourse"
    ) -> Dict[str, Any]:
        """
        Complète les informations détaillées d'une opportunité en verrouillant les données terrain.
        Le prompt et la validation s'adaptent au type : bourse, formation, emploi, stage, sejour, ong.
        """
        clients = getattr(self, "clients", None) or ([self.client] if getattr(self, "client", None) else [])
        if not clients:
            logger.info("Enrichissement IA sauté (aucune clé configurée).")
            return {}

        opp_type = normalize_opportunity_type(opportunity_type)
        context_text = scraped_context or "Non précisé"

        if opp_type == "formation":
            prompt = f"""Tu es un expert senior des formations professionnelles, alternances et dispositifs de formation rémunérée (Ausbildung, apprentissage, formation certifiante) pour la plateforme DrenoLearn.
Ton objectif est de produire une fiche de formation d'une qualité exceptionnelle, riche, complète et prête à être publiée.

Voici les INFORMATIONS VÉRIFIÉES SUR LE TERRAIN que tu dois STRICTEMENT RESPECTER :
- Nom exact de la formation : "{title}"
- Vrai lien officiel : {official_link}
- Pays d'accueil vérifié : {country}
- Date limite de candidature vérifiée : {deadline}
- Contexte extrait de la page source : {context_text}

IMPORTANT - DIRECTIVES D'EXCELLENCE :
1. Ne JAMAIS modifier la date limite vérifiée ci-dessus. Pour le pays d'accueil : s'il vaut "International" ou est vague, identifie IMPÉRATIVEMENT le vrai pays d'accueil en français depuis le contexte/l'URL dans "pays_detecte" (ne renvoie "International" que si la formation est réellement multi-pays ou 100% en ligne).
2. N'invente aucun montant, critère, durée, coût ou financement : appuie-toi en priorité sur les faits du contexte, et complète intelligemment avec des éléments réalistes du type de formation décrit.
3. RÈGLE D'OR : les listes (criteres, avantages, couverture, documents_requis, processus, filieres) ne doivent JAMAIS être vides. Fournis pour chacune 3 à 4 éléments précis et professionnels.
4. Rédige TOUT en FRANÇAIS soigné, clair et valorisant pour les candidats — Y COMPRIS le titre dans "titre_fr" (traduis le titre en français naturel tout en conservant les noms propres/sigles officiels comme Ausbildung, DAAD, etc.).

Règles de rédaction des champs :
- "titre_fr" : titre clair, naturel et professionnel EN FRANÇAIS (ne laisse jamais un titre en anglais ou allemand non traduit, sauf les noms propres d'organismes/programmes).
- "pays_detecte" : nom exact du pays d'accueil en français (ex: "Allemagne", "France", "Canada", "Sénégal", "Suisse"), ou "International" uniquement si multi-pays / 100% en ligne.
- "description" : 3 à 4 phrases présentant l'organisme formateur, la formation, le profil recherché et les débouchés.
- "organisme" : nom officiel et précis de l'organisme, de l'entreprise ou du centre de formation.
- "montant" : rémunération ou coût de la formation s'il apparaît dans le contexte ; sinon indique une formulation prudente cohérente avec formation_meta (ex: "Formation non rémunérée", "Frais de formation non précisés").
- "type_financement" : "Partiellement financé" si la formation est un contrat de formation rémunéré (alternance/apprentissage rémunéré), sinon "Non financé".
- "niveau_etudes" : liste parmi ["Licence", "Master", "Doctorat", "Tous niveaux"].
- "domaine_etudes" : 2 à 4 grands domaines (ex: ["Technique", "Bâtiment", "Santé"]).
- "criteres" : 3 à 4 critères concrets d'éligibilité (niveau scolaire, âge, langue, aptitudes).
- "avantages" : 3 à 4 avantages majeurs (rémunération si confirmée, expérience professionnelle, diplôme/reconnaissance, insertion).
- "couverture" : 2 à 3 éléments pris en charge ou précisés (rémunération, frais de formation, matériel, transport).
- "documents_requis" : 3 à 4 documents (CV, lettre de motivation, derniers bulletins/diplômes, pièce d'identité).
- "processus" : 3 étapes claires et chronologiques pour candidater.
- "filieres" : 3 à 5 spécialités ou métiers précis liés à la formation.
- "formation_meta" : objet avec les clés suivantes :
  - "nature" : UNE valeur exacte parmi "contrat_formation_remunere", "formation_non_remuneree", "formation_payante", "formation_gratuite". RÈGLE ALLEMAGNE / AUSBILDUNG : la grande majorité des formations duales en Allemagne (Ausbildung / Berufsausbildung) sont RÉMUNÉRÉES mensuellement → utilise "contrat_formation_remunere" par défaut pour toute Ausbildung duale, sauf si la page indique explicitement une formation scolaire non rémunérée ("schulische Ausbildung" sans salaire).
  - "remuneration" : montant ou fourchette mensuelle de rémunération si fourni (ex: "1 050 € à 1 250 € / mois"), sinon null.
  - "cout" : coût pour le candidat si fourni, sinon null.
  - "duree" : durée de la formation si fournie (ex: "3 ans", "8 semestres"), sinon null.
  - "langueRequise" : langue exigée/enseignée si fournie (ex: "Allemand (B1/B2)"), sinon null.
  - "diplomeVise" : diplôme ou certification visé si fourni, sinon null.
  - "reconnaissance" : reconnaissance ou équivalence si fournie, sinon null.
  - "dateDebut" : date de début au format YYYY-MM-DD si fournie, sinon null.
  - "visa" : informations visa/permis de travail si fournies, sinon null.
  - "ville" : ville exacte où se déroule la formation (ex: "Heidelberg", "Berlin", "Munich") si mentionnée, sinon null.
  - "postesDisponibles" : nombre de postes/places disponibles (entier ou libellé court) si mentionné, sinon null.
- "date_limite_detectee" : date limite clairement présente dans le contexte (YYYY-MM-DD ou textuel), sinon null.

Retourne UNIQUEMENT un objet JSON valide, sans balises markdown (pas de ```json), avec cette structure exacte :
{{
  "titre_fr": "Titre exact traduit et rédigé en français",
  "pays_detecte": "Allemagne",
  "organisme": "Nom officiel de l'organisme ou centre de formation",
  "description": "Description détaillée et engageante de 3 à 4 phrases...",
  "montant": "Rémunération ou coût indicatif",
  "type_financement": "Non financé",
  "niveau_etudes": ["Tous niveaux"],
  "domaine_etudes": ["Technique", "Industrie"],
  "criteres": ["Critère 1", "Critère 2", "Critère 3"],
  "avantages": ["Avantage 1", "Avantage 2", "Avantage 3"],
  "couverture": ["Élément 1", "Élément 2"],
  "documents_requis": ["CV à jour", "Lettre de motivation", "Derniers bulletins ou diplômes"],
  "processus": ["Étape 1", "Étape 2", "Étape 3"],
  "filieres": ["Spécialité 1", "Spécialité 2", "Spécialité 3"],
  "formation_meta": {{
    "nature": "formation_non_remuneree",
    "remuneration": null,
    "cout": null,
    "duree": null,
    "langueRequise": null,
    "diplomeVise": null,
    "reconnaissance": null,
    "dateDebut": null,
    "visa": null,
    "ville": null,
    "postesDisponibles": null
  }},
  "date_limite_detectee": null
}}"""
        elif opp_type == "emploi":
            prompt = f"""Tu es un expert senior du recrutement et des offres d'emploi en Afrique et à l'international pour la plateforme DrenoLearn.
Ton objectif est de produire une fiche d'offre d'emploi d'une qualité exceptionnelle, factuelle et prête à être publiée.

Voici les INFORMATIONS VÉRIFIÉES SUR LE TERRAIN que tu dois STRICTEMENT RESPECTER :
- Nom exact du poste : "{title}"
- Vrai lien officiel : {official_link}
- Pays d'accueil vérifié : {country}
- Date limite de candidature vérifiée : {deadline}
- Contexte extrait de la page source : {context_text}

IMPORTANT - DIRECTIVES D'EXCELLENCE :
1. Ne JAMAIS modifier la date limite vérifiée ci-dessus. Pour le pays d'accueil : s'il vaut "International" ou est vague, identifie IMPÉRATIVEMENT le vrai pays du poste en français depuis le contexte/l'URL/la ville dans "pays_detecte" (ne renvoie "International" que si le poste est 100% télétravail mondial sans pays fixe).
2. N'invente aucun montant, critère, salaire, avantage ou expérience : appuie-toi en priorité sur les faits du contexte, et complète intelligemment sans inventer de chiffres.
3. RÈGLE D'OR : les listes (criteres, avantages, couverture, documents_requis, processus, filieres) ne doivent JAMAIS être vides. Fournis pour chacune 3 à 4 éléments précis et professionnels.
4. Rédige TOUT en FRANÇAIS soigné, clair et valorisant pour les candidats — Y COMPRIS le titre du poste dans "titre_fr".

Règles de rédaction des champs :
- "titre_fr" : intitulé du poste clair et naturel EN FRANÇAIS (traduis si le titre source est en anglais, en gardant les noms d'entreprises/ONG officiels).
- "pays_detecte" : nom exact du pays du poste en français (ex: "Sénégal", "Côte d'Ivoire", "Cameroun", "Bénin", "Canada", "France", "Suisse"), ou "International" uniquement si 100% remote mondial.
- "description" : 3 à 4 phrases présentant l'employeur, le poste, les missions et le profil recherché.
- "organisme" : nom officiel de l'entreprise ou de l'organisation qui recrute.
- "montant" : salaire ou rémunération s'il apparaît dans le contexte, sinon "" (ne pas inventer).
- "type_financement" : toujours "Non financé" pour un emploi.
- "niveau_etudes" : ["Tous niveaux"] sauf exigence précise explicitement mentionnée.
- "domaine_etudes" : 2 à 4 domaines professionnels (ex: ["Finance", "Gestion", "Informatique"]).
- "criteres" : 3 à 4 critères concrets (diplôme/expérience requis, compétences, langues).
- "avantages" : 3 à 4 avantages liés au poste (salaire si confirmé, formation, évolution, couverture santé, télétravail).
- "couverture" : 2 à 3 éléments de rémunération ou avantages confirmés (salaire, primes, assurances).
- "documents_requis" : 3 à 4 documents (CV, lettre de motivation, diplômes, références).
- "processus" : 3 étapes claires et chronologiques pour postuler.
- "filieres" : 3 à 5 intitulés de postes ou spécialités proches.
- "emploi_meta" : objet avec les clés suivantes :
  - "entreprise" : nom de l'entreprise si fourni, sinon null.
  - "contrat" : type de contrat (CDI, CDD, temps plein, freelance...) si fourni, sinon null.
  - "salaire" : salaire si fourni, sinon null.
  - "ville" : ville du poste si fournie, sinon null.
  - "teletravail" : true/false uniquement si mentionné (télétravail/remote/hybride), sinon null.
  - "visaSponsorise" : true/false uniquement si mentionné, sinon null.
  - "secteur" : secteur d'activité si fourni, sinon null.
  - "experienceRequise" : expérience demandée si fournie, sinon null.
  - "langueRequise" : langue(s) exigée(s) si fournie(s), sinon null.
  - "dateDebut" : date de prise de poste si fournie, sinon null.
  - "postesDisponibles" : nombre entier de postes si mentionné, sinon null.
  - "emailCandidature" : adresse email officielle où envoyer le dossier (CV/LM) si l'annonce demande de postuler par email (ex: "recrutement@entreprise.com"), sinon null.
  - "objetCandidature" : objet exact demandé pour l'email de candidature s'il est précisé dans l'annonce, sinon null.
- "date_limite_detectee" : date limite clairement présente dans le contexte (YYYY-MM-DD ou textuel), sinon null.

Retourne UNIQUEMENT un objet JSON valide, sans balises markdown (pas de ```json), avec cette structure exacte :
{{
  "titre_fr": "Intitulé du poste en français",
  "pays_detecte": "Sénégal",
  "organisme": "Nom officiel de l'entreprise",
  "description": "Description détaillée et engageante de 3 à 4 phrases...",
  "montant": "Salaire indicatif si mentionné",
  "type_financement": "Non financé",
  "niveau_etudes": ["Tous niveaux"],
  "domaine_etudes": ["Gestion", "Finance"],
  "criteres": ["Critère 1", "Critère 2", "Critère 3"],
  "avantages": ["Avantage 1", "Avantage 2", "Avantage 3"],
  "couverture": ["Élément 1", "Élément 2"],
  "documents_requis": ["CV à jour", "Lettre de motivation", "Copies des diplômes", "Références professionnelles"],
  "processus": ["Étape 1", "Étape 2", "Étape 3"],
  "filieres": ["Métier 1", "Métier 2", "Métier 3"],
  "emploi_meta": {{
    "entreprise": null,
    "contrat": null,
    "salaire": null,
    "ville": null,
    "teletravail": null,
    "visaSponsorise": null,
    "secteur": null,
    "experienceRequise": null,
    "langueRequise": null,
    "dateDebut": null,
    "postesDisponibles": null,
    "emailCandidature": null,
    "objetCandidature": null
  }},
  "date_limite_detectee": null
}}"""
        else:
            prompt = f"""Tu es un expert senior spécialisé dans les opportunités (bourses d'études, stages, séjours, ONG) pour la plateforme DrenoLearn.
Ton objectif est de produire une fiche d'opportunité d'une qualité exceptionnelle, riche, complète et prête à être publiée (comme sur les meilleures fiches de DrenoLearn).

Voici les INFORMATIONS VÉRIFIÉES SUR LE TERRAIN que tu dois STRICTEMENT RESPECTER :
- Nom exact du programme : "{title}"
- Vrai lien officiel : {official_link}
- Pays d'accueil vérifié : {country}
- Date limite de candidature vérifiée : {deadline}
- Contexte extrait de la page source : {context_text}

IMPORTANT - DIRECTIVES D'EXCELLENCE :
1. Ne JAMAIS modifier la date limite vérifiée ci-dessus. Pour le pays d'accueil : s'il vaut "International" ou est vague, identifie IMPÉRATIVEMENT le vrai pays d'accueil en français depuis le contexte/l'université/l'URL dans "pays_detecte" (ne renvoie "International" que si le programme couvre réellement plusieurs pays ou est 100% en ligne).
2. N'invente aucun montant, critère farfelu ou mensonger : appuie-toi en priorité sur les faits du contexte, et complète intelligemment avec ton expertise approfondie des bourses universitaires internationales et des standards académiques pour fournir une fiche complète, dense et attractive.
3. RÈGLE D'OR : Les listes (criteres, avantages, couverture, documents_requis, processus, filieres) ne doivent JAMAIS être vides. Fournis pour chacune 3 à 4 éléments précis, professionnels et réalistes.
4. Rédige TOUT en FRANÇAIS soigné, clair, direct et valorisant pour les étudiants et chercheurs — Y COMPRIS le titre du programme dans "titre_fr".

Règles de rédaction des champs :
- "titre_fr" : titre clair, fidèle et naturel EN FRANÇAIS (traduis le titre s'il est en anglais, ex: "Bourse d'études DAAD EPOS en Allemagne" au lieu de "DAAD EPOS Scholarships in Germany", tout en gardant les noms propres d'universités et programmes célèbres).
- "pays_detecte" : nom exact du pays d'accueil en français (ex: "Allemagne", "Royaume-Uni", "États-Unis", "Canada", "Suisse", "Japon", "Pays-Bas"), ou "International" uniquement si le programme est réellement multi-pays / mondial.
- "description" : 3 à 4 phrases denses et percutantes. Présente l'organisme hôte, les objectifs du programme, le profil recherché et les opportunités académiques et professionnelles offertes.
- "organisme" : Le nom officiel et précis de l'université, institut, fondation ou ministère (ex: 'Alexander von Humboldt Institute for Internet and Society', 'Politecnico di Milano', 'Consortium Erasmus Mundus').
- "montant" : Précise le montant exact s'il apparaît dans le contexte (ex: '5 000 €', '10 000 €/an', '1 000 €/mois'), ou résume la prise en charge (ex: 'Exonération complète des frais de scolarité et allocation de subsistance').
- "type_financement" : "Entièrement financé" si tous les frais majeurs sont couverts, sinon "Partiellement financé".
- "niveau_etudes" : Liste parmi : ["Licence", "Master", "Doctorat", "Tous niveaux"].
- "domaine_etudes" : 2 à 4 grands domaines académiques généraux (ex: ["Intelligence Artificielle", "Informatique", "Sciences Sociales"]).
- "criteres" : Fournis 3 à 4 critères d'éligibilité concrets et bien formulés (niveau de diplôme préalable requis, statut d'étudiant international/chercheur, compétences linguistiques comme anglais B2/C1 ou français, excellence du dossier académique).
- "avantages" : Fournis 3 à 4 avantages majeurs concrets (allocation financière, expérience de recherche ou d'études internationale, accès à un réseau d'experts et d'alumni, encadrement de haut niveau).
- "couverture" : 2 à 3 postes pris en charge selon le type de financement (frais de scolarité, allocation mensuelle ou bourse forfaitaire, participation aux frais de séjour ou de déplacement).
- "documents_requis" : Fournis 3 à 4 documents indispensables pour candidater (Curriculum Vitae actualisé au format international, lettre de motivation ou projet de recherche, relevés de notes et diplômes certifiés, lettres de recommandation académiques).
- "processus" : Décris 3 étapes claires et chronologiques pour postuler (1. Consulter les directives officielles et vérifier l'éligibilité, 2. Rassembler l'ensemble des pièces requises, 3. Soumettre la candidature en ligne sur le portail officiel avant la date limite).
- "filieres" : 3 à 5 mentions ou spécialités précises adaptées au programme (ex: ["Intelligence Artificielle", "Éthique du numérique", "Science des données", "Gouvernance de l'information"]).
- "date_limite_detectee" : Si une date limite apparaît clairement dans le contexte, indique-la (format YYYY-MM-DD ou textuel), sinon indique null.

Retourne UNIQUEMENT un objet JSON valide, sans balises markdown (pas de ```json), avec cette structure exacte :
{{
  "titre_fr": "Titre clair et naturel en français",
  "pays_detecte": "Allemagne",
  "organisme": "Nom officiel de l'organisme ou université",
  "description": "Description détaillée et engageante de 3 à 4 phrases...",
  "montant": "Montant indicatif ou prise en charge",
  "type_financement": "Partiellement financé",
  "niveau_etudes": ["Master"],
  "domaine_etudes": ["Technologies", "Sciences Sociales"],
  "criteres": [
    "Être titulaire d'un diplôme universitaire pertinent...",
    "Démontrer un excellent dossier académique ou professionnel...",
    "Avoir une bonne maîtrise de l'anglais..."
  ],
  "avantages": [
    "Bourse financière pour soutenir les travaux de recherche...",
    "Intégration au sein d'un réseau international d'experts...",
    "Accès aux ressources et événements du programme..."
  ],
  "couverture": [
    "Indemnité forfaitaire de recherche...",
    "Prise en charge des frais de participation aux ateliers..."
  ],
  "documents_requis": [
    "Curriculum Vitae détaillé et à jour",
    "Lettre de motivation présentant le projet ou l'intérêt",
    "Copies des diplômes et relevés de notes",
    "Deux lettres de recommandation"
  ],
  "processus": [
    "Vérifier les conditions d'éligibilité sur le site officiel",
    "Préparer l'ensemble des pièces justificatives demandées",
    "Soumettre la candidature complète via le formulaire en ligne avant la clôture"
  ],
  "filieres": ["Spécialité 1", "Spécialité 2", "Spécialité 3"],
  "date_limite_detectee": null
}}"""

        logger.info("Appel Gemini pour enrichir : '%s'...", title)
        # Ordre de priorité :
        # Modèles vérifiés actifs sur la clé Gemini (2.0 obsolète)
        models_to_try = model_names or [
            "gemini-2.5-flash",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash-lite",
            "gemini-flash-latest",
        ]
        response = None
        has_quota_error = False

        # Essayer chaque client / clé API configurée successivement
        for client_idx, cl in enumerate(clients):
            self.client = cl
            client_had_quota_error = False

            for mod in models_to_try:
                try:
                    response = cl.models.generate_content(
                        model=mod,
                        contents=prompt
                    )

                    if response and response.text:
                        self.last_failure_reason = None
                        break

                except Exception as e:
                    err_str = str(e)
                    # Quota journalier ou minute épuisé
                    if "RESOURCE_EXHAUSTED" in err_str or "429" in err_str:
                        logger.warning(
                            "Quota épuisé pour %s sur clé Gemini #%d (bourse: '%s').",
                            mod, client_idx + 1, title
                        )
                        client_had_quota_error = True
                        has_quota_error = True
                        continue
                    # Service momentanément indisponible
                    elif "503" in err_str or "UNAVAILABLE" in err_str:
                        logger.warning(
                            "Modèle %s indisponible pour '%s'. Passage au modèle suivant.", mod, title
                        )
                        continue
                    # Modèle inexistant/supprimé
                    elif "404" in err_str or "NOT_FOUND" in err_str:
                        logger.warning(
                            "Modèle %s introuvable. Passage au modèle suivant.", mod
                        )
                        continue
                    else:
                        logger.warning("Échec avec %s pour '%s' : %s. Essai suivant...", mod, title, e)

            if response and response.text:
                break

            if client_had_quota_error and client_idx + 1 < len(self.clients):
                logger.info(
                    "🔄 Bascule automatique vers la clé API Gemini #%d pour '%s'...",
                    client_idx + 2, title
                )

        if not response or not response.text:
            if has_quota_error:
                self.is_quota_exhausted = True
                self.last_failure_reason = "quota_exhausted"
            else:
                self.last_failure_reason = "model_unavailable"
            logger.error("Aucun modèle Gemini n'a pu répondre pour '%s' (Raison: %s)", title, self.last_failure_reason)
            return {}

        try:
            raw_text = response.text or ""
            clean_text = raw_text.replace("```json", "").replace("```", "").strip()

            # Extraction du JSON via Regex au cas où Gemini ajoute du texte avant/après
            match = re.search(r"\{[\s\S]*\}", clean_text)
            if not match:
                self.last_failure_reason = "invalid_json"
                logger.error("Réponse Gemini non-JSON reçue pour '%s'", title)
                return {}

            data = json.loads(match.group(0))

            # Validation et normalisation des valeurs strictes par type d'opportunité
            default_niveau = ["Master"]

            if opp_type == "formation":
                data["formation_meta"] = normalize_formation_meta(data.get("formation_meta"))
                data.pop("emploi_meta", None)
                nature = data["formation_meta"].get("nature")
                data["type_financement"] = (
                    "Partiellement financé" if nature == "contrat_formation_remunere" else "Non financé"
                )
                default_niveau = ["Tous niveaux"]
            elif opp_type == "emploi":
                data["emploi_meta"] = normalize_emploi_meta(data.get("emploi_meta"))
                data.pop("formation_meta", None)
                data["type_financement"] = "Non financé"
                default_niveau = ["Tous niveaux"]
            else:
                data.pop("formation_meta", None)
                data.pop("emploi_meta", None)
                if data.get("type_financement") not in ALLOWED_FINANCEMENT:
                    data["type_financement"] = "Entièrement financé"

            if isinstance(data.get("niveau_etudes"), list):
                valid_niveaux = [n for n in data["niveau_etudes"] if n in ALLOWED_NIVEAUX]
                data["niveau_etudes"] = valid_niveaux if valid_niveaux else default_niveau
            else:
                data["niveau_etudes"] = default_niveau

            # Nettoyer titre_fr et pays_detecte
            if isinstance(data.get("titre_fr"), str):
                data["titre_fr"] = data["titre_fr"].strip()
            else:
                data.pop("titre_fr", None)

            if isinstance(data.get("pays_detecte"), str):
                data["pays_detecte"] = data["pays_detecte"].strip()
            else:
                data.pop("pays_detecte", None)

            # Garantir les listes
            for field in ["domaine_etudes", "criteres", "avantages", "couverture", "documents_requis", "processus", "filieres"]:
                if not isinstance(data.get(field), list):
                    data[field] = []

            logger.info("Enrichissement IA réussi pour '%s' (Type: %s, Organisme: %s)", title, opp_type, data.get("organisme"))
            return data

        except Exception as e:
            self.last_failure_reason = f"exception_{e}"
            logger.error("Erreur lors du décodage de la réponse Gemini pour '%s' : %s", title, e)
            return {}
