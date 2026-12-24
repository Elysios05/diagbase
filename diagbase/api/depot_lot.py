"""Batch deposit (issue #215): several files, or a .zip archive, in one sending.

An archive is opened from the uploaded file (spooled on disk by the server, never read whole
into memory) and each document in it is deposited like a file sent on its own, one at a time.

Protections:

- **paths** ("zip slip"): nothing is ever written under the member's name (documents are stored
  by their SHA-256), and a member whose path is absolute or climbs (``..``) is refused anyway;
- **bombs**: each member is read with a cap (:data:`~diagbase.pipeline.depot.MAX_SIZE` + 1
  byte, whatever size the archive declares), the decompressed total of one archive is capped
  (:data:`MAX_DECOMPRESSE`), as are its number of entries (:data:`MAX_ENTREES_ARCHIVE`); an
  archive inside an archive and an encrypted member are refused;
- **count**: one sending deposits :data:`MAX_DOCUMENTS` documents at most (files and documents
  of archives together); the following ones are refused with a message.

Folders, and the hidden files some systems add (``__MACOSX/``, ``.DS_Store``), are skipped.
"""

from __future__ import annotations

import io
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import BinaryIO

from diagbase.pipeline.depot import MAX_SIZE

MO = 1024 * 1024
MAX_DOCUMENTS = 200
MAX_ARCHIVE = 200 * MO  # size of the .zip as sent
MAX_DECOMPRESSE = 500 * MO  # documents of one archive, decompressed
MAX_ENTREES_ARCHIVE = 1000  # entries of one archive (folders and skipped files included)
ZIP_MAGIC = b"PK\x03\x04"


@dataclass
class Element:
    """A document to deposit (``contenu``) or refused before deposit (``refus``)."""

    affiche: str  # name shown in the result: "lot.zip › dossier/a.pdf" for a member
    nom: str  # name given to the deposit (file name without folders)
    contenu: bytes | None = None
    refus: str | None = None


def est_archive(fichier: BinaryIO) -> bool:
    """A zip archive that is not a Word document (a .docx is a zip too)."""
    fichier.seek(0)
    debut = fichier.read(4)
    fichier.seek(0)
    if debut != ZIP_MAGIC:
        return False
    try:
        with zipfile.ZipFile(fichier) as z:
            return "word/document.xml" not in z.namelist()
    except zipfile.BadZipFile:
        return False
    finally:
        fichier.seek(0)


def _ignore(chemin: str) -> bool:
    parts = PurePosixPath(chemin).parts
    return chemin.endswith("/") or any(p == "__MACOSX" or p.startswith(".") for p in parts)


def _chemin_piege(chemin: str) -> bool:
    chemin = chemin.replace("\\", "/")
    return (
        chemin.startswith("/")
        or (len(chemin) > 1 and chemin[1] == ":")  # "C:/…"
        or ".." in PurePosixPath(chemin).parts
    )


def deplier(nom_archive: str, fichier: BinaryIO) -> Iterator[Element]:
    """The documents of an archive, in its order, each read with its cap."""
    try:
        z = zipfile.ZipFile(fichier)
    except zipfile.BadZipFile:
        yield Element(nom_archive, nom_archive, refus=f"« {nom_archive} » : archive illisible")
        return
    with z:
        entrees = z.infolist()
        if len(entrees) > MAX_ENTREES_ARCHIVE:
            yield Element(
                nom_archive,
                nom_archive,
                refus=(f"« {nom_archive} » : plus de {MAX_ENTREES_ARCHIVE} entrées dans l'archive"),
            )
            return
        total = 0
        for info in entrees:
            chemin = info.filename
            if _ignore(chemin) and not _chemin_piege(chemin):
                continue
            affiche = f"{nom_archive} › {chemin}"
            nom = PurePosixPath(chemin.replace("\\", "/")).name or chemin
            if _chemin_piege(chemin):
                yield Element(affiche, nom, refus=f"« {affiche} » : chemin refusé dans l'archive")
                continue
            if info.flag_bits & 0x1:
                yield Element(affiche, nom, refus=f"« {affiche} » : fichier chiffré")
                continue
            if info.file_size > MAX_SIZE:
                yield Element(affiche, nom, refus=_trop_gros(affiche))
                continue
            try:
                with z.open(info) as membre:
                    contenu = membre.read(MAX_SIZE + 1)  # never trust the declared size
            except (zipfile.BadZipFile, zlib.error, NotImplementedError, OSError, EOFError):
                yield Element(affiche, nom, refus=f"« {affiche} » : illisible dans l'archive")
                continue
            if len(contenu) > MAX_SIZE:
                yield Element(affiche, nom, refus=_trop_gros(affiche))
                continue
            total += len(contenu)
            if total > MAX_DECOMPRESSE:
                yield Element(
                    affiche,
                    nom,
                    refus=(
                        f"« {nom_archive} » : plus de {MAX_DECOMPRESSE // MO} Mo une fois "
                        "décompressée : documents suivants ignorés"
                    ),
                )
                return
            if contenu.startswith(ZIP_MAGIC) and not _est_word(contenu):
                yield Element(affiche, nom, refus=f"« {affiche} » : archive dans une archive")
                continue
            yield Element(affiche, nom, contenu=contenu)


def _est_word(contenu: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(contenu)) as z:
            return "word/document.xml" in z.namelist()
    except zipfile.BadZipFile:
        return False


def _trop_gros(nom: str) -> str:
    return f"« {nom} » dépasse {MAX_SIZE // MO} Mo"


def refus_limite(nom: str) -> str:
    return f"« {nom} » : limite de {MAX_DOCUMENTS} documents par envoi atteinte"
