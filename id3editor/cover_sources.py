"""Sources de pochettes en ligne.

Chaque source transforme une recherche en une URL, puis la réponse JSON en liste de résultats.
Le réseau est géré par la fenêtre de recherche ; ajouter une source = ajouter une classe à SOURCES.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from PySide6.QtCore import QLocale

# Pas d'adresse de contact dans l'en-tête : MusicBrainz la recommande, mais fonctionne sans
USER_AGENT = b"ID3Editor/3.0"


@dataclass
class CoverResult:
    source: str
    title: str
    artist: str
    thumbnail_url: str
    image_urls: tuple[str, ...]  # adresses de l'image en grand, essayées dans l'ordre
    size_label: str  # taille annoncée de l'image, la taille réelle n'est connue qu'au téléchargement


class CoverSource:
    name = ""
    min_interval_ms = 0  # délai minimal entre deux requêtes (limite imposée par le service)
    enabled_by_default = True  # case cochée tant que l'utilisateur n'a pas changé le choix des sources

    def search_url(self, query: str) -> str:
        raise NotImplementedError

    def parse(self, data: dict) -> list[CoverResult]:
        raise NotImplementedError


class DeezerSource(CoverSource):
    name = "Deezer"

    def search_url(self, query: str) -> str:
        return f"https://api.deezer.com/search/album?limit=25&q={quote(query)}"

    def parse(self, data: dict) -> list[CoverResult]:
        return [CoverResult(self.name, album.get("title", ""), album.get("artist", {}).get("name", ""),
                            album["cover_medium"], (album["cover_xl"],), "1000×1000")
                for album in data.get("data", []) if album.get("cover_medium") and album.get("cover_xl")]


class ITunesSource(CoverSource):
    name = "iTunes"

    def search_url(self, query: str) -> str:
        # Catalogue du pays du système (FR, BE…), les éditions disponibles varient selon le pays
        country = QLocale.system().name().partition("_")[2] or "US"
        return f"https://itunes.apple.com/search?entity=album&limit=25&country={country}&term={quote(query)}"

    def parse(self, data: dict) -> list[CoverResult]:
        results = []
        for album in data.get("results", []):
            url = album.get("artworkUrl100", "")
            if "100x100bb" not in url:
                continue
            # La taille demandée est plafonnée par Apple à celle de l'image d'origine (souvent 600 à 1400 px)
            results.append(CoverResult(self.name, album.get("collectionName", ""), album.get("artistName", ""),
                                       url.replace("100x100bb", "250x250bb"),
                                       (url.replace("100x100bb", "1400x1400bb"),), "jusqu'à 1400"))
        return results


class MusicBrainzSource(CoverSource):
    """Recherche dans MusicBrainz, images servies par Cover Art Archive."""
    name = "MusicBrainz"
    min_interval_ms = 1100  # MusicBrainz limite à une requête par seconde
    # Sans contact dans l'en-tête User-Agent, MusicBrainz refuse souvent les requêtes (erreur 503)
    enabled_by_default = False

    def search_url(self, query: str) -> str:
        return f"https://musicbrainz.org/ws/2/release-group/?fmt=json&limit=15&query={quote(query)}"

    def parse(self, data: dict) -> list[CoverResult]:
        results = []
        for group in data.get("release-groups", []):
            artist = "".join(credit.get("name", "") + credit.get("joinphrase", "")
                             for credit in group.get("artist-credit", []))
            base = f"https://coverartarchive.org/release-group/{group['id']}"
            # Les albums sans pochette renvoient une erreur 404 sur la vignette : ils sont alors retirés.
            # La version 1200 px peut manquer : repli sur l'image d'origine.
            results.append(CoverResult(self.name, group.get("title", ""), artist, f"{base}/front-250",
                                       (f"{base}/front-1200", f"{base}/front"), "jusqu'à 1200"))
        return results


SOURCES: list[CoverSource] = [DeezerSource(), ITunesSource(), MusicBrainzSource()]
