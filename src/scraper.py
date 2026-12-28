"""
Module scraper.py
-----------------
Seule et unique porte d'entrée vers Crawl4AI pour tout le projet.
Garantit :
- L'exécution économe en RAM (une page à la fois, fermeture propre).
- Le respect strict de robots.txt et une cadence respectueuse (délai configurable).
- Une gestion d'erreur robuste (un échec ne fait jamais planter le reste du scraping).
"""

import asyncio
import logging
import os
import re
from urllib.parse import urlparse
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

# Configuration du journal (logs)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s"
)
logger = logging.getLogger("Scraper")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


@dataclass
class ScrapeResult:
    """Résultat standardisé d'une tentative de scraping."""
    url: str
    success: bool
    status_code: Optional[int] = None
    html: str = ""
    markdown: str = ""
    error_message: Optional[str] = None


class PoliteScraper:
    """
    Scraper respectueux des sites et optimisé pour une machine avec peu de RAM.
    """

    def __init__(self, delay_seconds: float = 3.0):
        self.delay_seconds = delay_seconds
        # Cache des contenus robots.txt (None si absent/indisponible => accès autorisé).
        self._robots_cache: Dict[str, Optional[str]] = {}
        self._crawler: Optional[AsyncWebCrawler] = None

    @staticmethod
    def _parse_robots_groups(robots_text: str) -> List[dict]:
        """Découpe un robots.txt en groupes (user-agents + règles Allow/Disallow)."""
        groups: List[dict] = []
        current: Optional[dict] = None
        last_line_was_agent = False

        for raw_line in robots_text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()

            if key == "user-agent":
                if current is None or not last_line_was_agent:
                    current = {"agents": [], "rules": []}
                    groups.append(current)
                current["agents"].append(value.lower())
                last_line_was_agent = True
            elif key in ("allow", "disallow"):
                if current is None:
                    current = {"agents": [], "rules": []}
                    groups.append(current)
                if value:
                    current["rules"].append((key, value))
                # Un Disallow vide n'interdit rien ; Allow vide n'autorise rien de spécial.
                last_line_was_agent = False
            else:
                last_line_was_agent = False

        return groups

    @staticmethod
    def _robots_pattern_matches(pattern: str, target_path: str) -> bool:
        """Applique un motif robots.txt (wildcards * et ancrage $) à un chemin."""
        anchored = pattern.endswith("$")
        core = pattern[:-1] if anchored else pattern
        regex = "^" + "".join(".*" if char == "*" else re.escape(char) for char in core)
        if anchored:
            regex += "$"
        return re.match(regex, target_path) is not None

    @classmethod
    def _is_allowed_by_robots_text(cls, robots_text: str, user_agent: str, path: str) -> bool:
        """
        Évalue l'autorisation selon la sémantique RFC 9309 : le motif le plus long
        l'emporte, et en cas d'égalité Allow gagne sur Disallow.
        """
        groups = cls._parse_robots_groups(robots_text)
        if not groups:
            return True

        ua_lower = user_agent.lower()
        specific_matches: List[Tuple[int, dict]] = []
        wildcard_groups: List[dict] = []

        for group in groups:
            best_len = 0
            for agent in group["agents"]:
                if agent == "*":
                    wildcard_groups.append(group)
                    continue
                if agent and agent in ua_lower and len(agent) > best_len:
                    best_len = len(agent)
            if best_len:
                specific_matches.append((best_len, group))

        selected_rules: List[Tuple[str, str]] = []
        if specific_matches:
            max_len = max(length for length, _ in specific_matches)
            for length, group in specific_matches:
                if length == max_len:
                    selected_rules.extend(group["rules"])
        else:
            for group in wildcard_groups:
                selected_rules.extend(group["rules"])

        if not selected_rules:
            return True

        matched: List[Tuple[int, bool]] = []
        for directive, pattern in selected_rules:
            if cls._robots_pattern_matches(pattern, path):
                matched.append((len(pattern), directive == "allow"))

        if not matched:
            return True

        longest = max(length for length, _ in matched)
        return any(allowed for length, allowed in matched if length == longest)

    def is_allowed_by_robots(self, url: str) -> bool:
        """
        Vérifie si le fichier robots.txt du site autorise la lecture de cette URL.
        Si robots.txt est indisponible ou illisible, on autorise prudemment.
        """
        try:
            import requests

            parsed = urlparse(url)
            base_url = f"{parsed.scheme}://{parsed.netloc}"
            robots_url = f"{base_url}/robots.txt"

            if base_url not in self._robots_cache:
                # On utilise requests avec notre User-Agent pour éviter le blocage du header par défaut de Python
                resp = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=10)
                # Si robots.txt n'existe pas (ex. 404), l'accès est considéré autorisé
                self._robots_cache[base_url] = resp.text if resp.status_code == 200 else None

            robots_text = self._robots_cache[base_url]
            if not robots_text or not robots_text.strip():
                return True

            target_path = parsed.path or "/"
            if parsed.query:
                target_path = f"{target_path}?{parsed.query}"
            return self._is_allowed_by_robots_text(robots_text, USER_AGENT, target_path)
        except Exception as e:
            logger.warning("Impossible de lire robots.txt pour %s : %s. Poursuite prudente.", url, e)
            return True

    async def __aenter__(self):
        """Initialisation propre de l'instance Crawl4AI."""
        proxy_url = os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY") or None
        browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            user_agent=USER_AGENT,
            proxy=proxy_url,
            extra_args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
            ]
        )
        self._crawler = AsyncWebCrawler(config=browser_config)
        await self._crawler.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Fermeture garantie du navigateur pour libérer la mémoire vive (RAM)."""
        if self._crawler:
            await self._crawler.close()
            self._crawler = None

    async def scrape(self, url: str) -> ScrapeResult:
        """
        Scrape une URL unique.
        - Vérifie d'abord robots.txt.
        - Respecte un temps de pause avant la requête pour ne pas saturer le serveur distant.
        - Capture toute exception pour ne jamais interrompre le traitement global.
        """
        logger.info("Vérification robots.txt pour : %s", url)
        if not self.is_allowed_by_robots(url):
            msg = f"Scraping interdit par robots.txt pour {url}"
            logger.warning(msg)
            return ScrapeResult(url=url, success=False, error_message=msg)

        logger.info("Pause de courtoisie (%.1fs) avant requête...", self.delay_seconds)
        await asyncio.sleep(self.delay_seconds)

        if not self._crawler:
            raise RuntimeError("Le scraper doit être utilisé dans un bloc 'async with PoliteScraper()'.")

        try:
            logger.info("Extraction en cours : %s", url)
            run_config = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                page_timeout=30000,   # 30 secondes max par page
                scan_full_page=False  # Pas de défilement infini superflu = économie de RAM
            )
            result = await self._crawler.arun(url=url, config=run_config)

            if not result.success:
                logger.error("Échec du scraping pour %s : %s", url, result.error_message)
                return ScrapeResult(
                    url=url,
                    success=False,
                    status_code=result.status_code,
                    error_message=result.error_message or "Échec inconnu Crawl4AI"
                )

            logger.info("Succès : %s (HTML récupéré : %d caractères)", url, len(result.html or ""))
            return ScrapeResult(
                url=url,
                success=True,
                status_code=result.status_code or 200,
                html=result.html or "",
                markdown=result.markdown or ""
            )

        except Exception as exc:
            logger.exception("Erreur inattendue pendant le scraping de %s : %s", url, exc)
            return ScrapeResult(url=url, success=False, error_message=str(exc))
