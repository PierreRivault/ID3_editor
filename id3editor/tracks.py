"""Lecture et écriture des tags ID3 des fichiers MP3, indépendamment de l'interface."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from mutagen.easyid3 import EasyID3
from mutagen.id3 import APIC, ID3, ID3NoHeaderError  # pyright: ignore[reportPrivateImportUsage]

# Tags édités, dans l'ordre des colonnes (noms EasyID3)
TAG_KEYS = ("title", "genre", "album", "date", "composer", "artist", "tracknumber")

_FRONT_COVER = 3  # Type APIC "Cover (front)"
_INVALID_FILENAME_CHARS = set('<>:"/\\|?*')


@dataclass
class Cover:
    data: bytes
    mime: str


@dataclass(eq=False)  # eq=False : comparaison et hash par identité, pour servir de clé de cache
class Track:
    path: Path
    tags: dict[str, str]
    cover: Cover | None = None
    cover_modified: bool = False
    original_tags: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self.original_tags = dict(self.tags)

    @property
    def filename(self) -> str:
        return self.path.name

    @property
    def is_modified(self) -> bool:
        return self.cover_modified or self.tags != self.original_tags

    def is_tag_modified(self, key: str) -> bool:
        return self.tags[key] != self.original_tags[key]

    def set_tag(self, key: str, value: str) -> bool:
        """Modifie un tag en mémoire. Renvoie True si la valeur a changé."""
        if self.tags[key] == value:
            return False
        self.tags[key] = value
        return True

    def set_cover(self, cover: Cover | None) -> None:
        self.cover = cover
        self.cover_modified = True


def read_folder(folder: Path) -> tuple[list[Track], list[str]]:
    """Charge les MP3 du dossier. Renvoie les pistes lues et les erreurs rencontrées."""
    tracks: list[Track] = []
    errors: list[str] = []
    for path in sorted(folder.glob("*.mp3"), key=lambda p: p.name.lower()):
        try:
            tracks.append(read_track(path))
        except Exception as error:  # un fichier illisible ne doit pas empêcher d'ouvrir les autres
            errors.append(f"{path.name} : {error}")
    return tracks, errors


def read_track(path: Path) -> Track:
    try:
        easy = EasyID3(path)
    except ID3NoHeaderError:
        return Track(path, {key: "" for key in TAG_KEYS})
    tags = {}
    for key in TAG_KEYS:
        values = easy.get(key)
        tags[key] = values[0] if values else ""
    return Track(path, tags, _read_cover(path))


def _read_cover(path: Path) -> Cover | None:
    apics = ID3(path).getall("APIC")
    if not apics:
        return None
    apic = next((a for a in apics if a.type == _FRONT_COVER), apics[0])
    return Cover(apic.data, apic.mime)


def save_track(track: Track) -> None:
    """Écrit les tags et la pochette, puis renomme le fichier d'après le titre.

    Lève une exception si l'écriture ou le renommage échoue. Les tags sont
    considérés comme enregistrés dès qu'ils sont écrits, même si le renommage échoue.
    """
    tags = {key: value.strip() for key, value in track.tags.items()}

    try:
        easy = EasyID3(track.path)
    except ID3NoHeaderError:
        easy = EasyID3()
    for key in TAG_KEYS:
        _set_or_delete(easy, key, tags[key])
    # L'interprète est aussi écrit dans "performer" pour la compatibilité avec plus de lecteurs
    _set_or_delete(easy, "performer", tags["artist"])
    easy.save(track.path, v2_version=3)

    if track.cover_modified:
        id3 = ID3(track.path)
        id3.delall("APIC")
        if track.cover:
            id3.add(APIC(encoding=3, mime=track.cover.mime, type=_FRONT_COVER, desc="",
                         data=track.cover.data))
        id3.save(v2_version=3)

    track.tags = tags
    track.original_tags = dict(tags)
    track.cover_modified = False

    _rename_after_title(track)


def _set_or_delete(easy: EasyID3, key: str, value: str) -> None:
    if value:
        easy[key] = value
    elif key in easy:
        del easy[key]


def filename_for_title(title: str) -> str | None:
    """Nom de fichier dérivé du titre, sans les caractères interdits par Windows."""
    name = "".join("_" if c in _INVALID_FILENAME_CHARS or ord(c) < 32 else c for c in title.strip())
    name = name.rstrip(" .")
    return f"{name}.mp3" if name else None


def _rename_after_title(track: Track) -> None:
    new_name = filename_for_title(track.tags["title"])
    if not new_name or new_name == track.path.name:
        return
    target = track.path.with_name(new_name)
    # samefile : autorise un simple changement de casse sous Windows
    if target.exists() and not target.samefile(track.path):
        raise FileExistsError(f"tags enregistrés, mais renommage impossible : {new_name} existe déjà")
    track.path = track.path.rename(target)
