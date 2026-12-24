"""Deposit of a PDF or Word (.docx) document, by API or watched folder (SPEC §4).

A PDF holding several diagnostics (a bundle, « liasse ») is split at deposit time: one
``Liasse`` for the whole PDF, then one report per diagnostic, each with its own file.

The format is checked on the content, never on the file name (see ``detect_format``).

Rules for a file already known (same SHA-256, or same file name while under review):
- to review, rejected or in error (REVIEW_REQUIRED, REJECTED, ERROR) -> replaced and reset
  (counters, extraction, decisions), then processed again;
- in progress -> refused;
- finished (COMMITTED, ARCHIVED) -> de-duplicated by fingerprint.

Messages name a state by its French label (``LIBELLES_STATUT``), never by its code.

Domain (docs/domaines.md §5): the depositor may choose the domain of the document (API
parameter ``domaine``, or a sub-folder ``inbox/<domaine>/`` of the watched folder). It is then
written in ``Rapport.domaine`` at once and limits the type detection (splitting included) to
that domain's types. Without it, every domain is looked at and the worker fills
``Rapport.domaine`` at extraction, from the detected type. Each deposit says it again: a file
under review deposited again takes the domain of the new deposit (``None`` = detected again).
"""

from __future__ import annotations

import hashlib
import io
import logging
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase.config import Settings
from diagbase.extraction.decoupage import (
    Segment,
    decouper_pages,
    extraire_pages,
    lire_pour_decoupage,
)
from diagbase.historique import noter_differences
from diagbase.models import SourceChangement, Statut
from diagbase.pipeline.states import IN_PROGRESS, REPLACEABLE, TERMINAL, journal, transition

log = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")  # Word 97-2003 (.doc) and other old Office files
MAX_SIZE = 50 * 1024 * 1024
# Limits of what a small file can unfold into: they protect the memory of the server.
MAX_PAGES = 2000
MAX_SURFACE_PT2 = 12_000_000  # one page, in square points: twice an A0 poster (8 million)
MAX_DOCX_DECOMPRESSE = 300 * 1024 * 1024
# French label of each state, as on screen (web/src/labels.ts; a test keeps both in step).
LIBELLES_STATUT: dict[Statut, str] = {
    Statut.DISCOVERED: "Déposé",
    Statut.EXTRACTING: "Extraction en cours",
    Statut.EXTRACTED: "Extrait",
    Statut.PARSED: "Structuré",
    Statut.VALIDATED: "Validé",
    Statut.COMMITTED: "Versé",
    Statut.ARCHIVED: "Archivé",
    Statut.REVIEW_REQUIRED: "À revoir",
    Statut.REJECTED: "Rejeté",
    Statut.ERROR: "Erreur",
}

WATCHED_SUFFIXES = {".pdf", ".docx", ".doc"}  # .doc is picked up only to be refused with a reason
ACCEPTED_FORMATS = {"pdf": "PDF", "docx": "Word (.docx)"}


class DepotRefuse(ValueError):
    pass


def check_domain(domaine: str | None) -> None:
    """``DepotRefuse`` (French message) unless ``domaine`` is None or a registered domain."""
    from diagbase.domaines import DOMAINES

    if domaine is not None and domaine not in DOMAINES:
        connus = ", ".join(DOMAINES)
        raise DepotRefuse(f"domaine inconnu : « {domaine} » (domaines connus : {connus})")


@dataclass
class DepotResultat:
    rapport: m.Rapport  # the first report of the file (the only one for a single diagnostic)
    action: str  # "cree" | "remplace" | "doublon"
    message: str
    # Every report of the file: one per diagnostic when the file is a bundle (liasse).
    rapports: list[m.Rapport] = field(default_factory=list)
    liasse: m.Liasse | None = None

    def __post_init__(self) -> None:
        if not self.rapports:
            self.rapports = [self.rapport]

    @property
    def nb_rapports(self) -> int:
        return len(self.rapports)


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def detect_format(content: bytes) -> str | None:
    """Return ``"pdf"``, ``"docx"`` or ``None`` by looking at the bytes, not the file name."""
    if content.startswith(PDF_MAGIC):
        return "pdf"
    if content.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                if "word/document.xml" in z.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            return None
    return None


def refusal_reason(name: str, content: bytes) -> str | None:
    """French reason why this content cannot be deposited, or ``None`` if it is accepted."""
    if detect_format(content) is not None:
        return None
    if content.startswith(OLE_MAGIC):
        return (
            f"« {name} » : format Word 97-2003 (.doc) non pris en charge : "
            "enregistrer le document en .docx"
        )
    return f"« {name} » n'est ni un PDF ni un document Word (.docx) : formats acceptés : PDF, .docx"


def trop_volumineux(name: str, content: bytes, fmt: str) -> str | None:
    """French reason why a small file would unfold into too much, or ``None``."""
    if fmt == "docx":
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            total = sum(info.file_size for info in z.infolist())
        if total > MAX_DOCX_DECOMPRESSE:
            limite = MAX_DOCX_DECOMPRESSE // (1024 * 1024)
            return f"« {name} » dépasse {limite} Mo une fois décompressé"
        return None
    import pypdfium2 as pdfium

    from diagbase.pdfium_verrou import PDFIUM

    with PDFIUM:
        try:
            document = pdfium.PdfDocument(content)
        except pdfium.PdfiumError:
            return None  # unreadable: the extraction reports it, as before
        try:
            nb = len(document)
            if nb > MAX_PAGES:
                return f"« {name} » a {nb} pages : {MAX_PAGES} au plus"
            for index in range(nb):
                try:
                    largeur, hauteur = document.get_page_size(index)
                except pdfium.PdfiumError:
                    continue
                if largeur * hauteur > MAX_SURFACE_PT2:
                    return f"« {name} » : la page {index + 1} est démesurée"
        finally:
            document.close()
    return None


def _store(content: bytes, digest: str, settings: Settings, fmt: str = "pdf") -> Path:
    target = settings.storage_dir / digest[:2] / f"{digest}.{fmt}"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(content)
    return target


def _reset(rapport: m.Rapport) -> None:
    rapport.retry_structure = 0
    rapport.retry_donnees = 0
    rapport.score_qualite = None
    rapport.sortie_brute = None
    rapport.json_extrait = None
    rapport.positions = None
    rapport.evaluation = None
    rapport.neutralisations = []
    rapport.revu_par_humain = False
    rapport.message_erreur = None
    rapport.verrou_par = None
    rapport.verrou_jusqua = None


def _redeposit(
    session: Session,
    known: m.Rapport,
    name: str,
    depose_par: str,
    refuse_in_progress: bool = True,
    domaine: str | None = None,
) -> str:
    """Apply the rules for a file already known to one report; return the action.

    In progress: ``DepotRefuse`` (or ``"en_cours"`` with ``refuse_in_progress=False``)."""
    statut = Statut(known.statut)
    if statut in REPLACEABLE:
        noter_differences(
            session,
            known.id,
            known.json_extrait,
            None,
            source=SourceChangement.RELANCE,
            utilisateur=depose_par,
            motif=f"« {name} » redéposé",
        )
        _reset(known)
        known.depose_par = depose_par
        known.domaine = domaine  # the new deposit's choice; None: detected again
        if known.liasse_id is None:
            known.fichier_source = name
        transition(
            session, known, Statut.DISCOVERED, depose_par, f"« {name} » redéposé : réinitialisé"
        )
        return "remplace"
    if statut in IN_PROGRESS:
        if refuse_in_progress:
            raise DepotRefuse(
                f"« {name} » est déjà en cours de traitement "
                f"(rapport n° {known.id}, état « {LIBELLES_STATUT[statut]} »)."
            )
        return "en_cours"
    assert statut in TERMINAL
    journal(session, known.id, "doublon", depose_par, f"« {name} » déjà connu (empreinte)")
    return "doublon"


def _create_rapport(
    session: Session,
    name: str,
    path: Path,
    digest: str,
    depose_par: str,
    detail: str,
    liasse: m.Liasse | None = None,
    pages: tuple[int, int] | None = None,
    domaine: str | None = None,
) -> m.Rapport | None:
    """A new DISCOVERED report with its ``depot`` journal line; ``None`` if the same content was
    registered at the same moment by someone else."""
    rapport = m.Rapport(
        fichier_source=name,
        chemin_stockage=str(path),
        empreinte_sha256=digest,
        depose_par=depose_par,
        statut=Statut.DISCOVERED.value,
        neutralisations=[],
        liasse_id=liasse.id if liasse is not None else None,
        pages_liasse_debut=pages[0] if pages else None,
        pages_liasse_fin=pages[1] if pages else None,
        domaine=domaine,
    )
    try:
        with session.begin_nested():  # concurrent deposit of the same content
            session.add(rapport)
            session.flush()
    except IntegrityError:
        return None
    session.add(
        m.Journal(
            rapport_id=rapport.id,
            evenement="depot",
            etat_avant=None,
            etat_apres=Statut.DISCOVERED.value,
            acteur=depose_par,
            detail=detail,
        )
    )
    session.flush()
    return rapport


def _page_count(path: Path) -> int:
    """Number of pages, 0 if the PDF cannot be opened (it then goes through as one report and
    the extraction reports the problem, as before)."""
    import pypdfium2 as pdfium

    from diagbase.pdfium_verrou import PDFIUM

    with PDFIUM:
        try:
            document = pdfium.PdfDocument(str(path))
        except Exception:
            return 0
        try:
            return len(document)
        finally:
            document.close()


def _split(path: Path, domaine: str | None = None) -> tuple[list[Segment], int]:
    """Segments of a stored PDF, read on its text layer; a scanned page is read by OCR on its
    top only (where report titles sit, #118), not fully: the extraction reads each report
    afterwards. A one-page or unreadable PDF gives no segment: it is deposited as a single
    report, as before."""
    if _page_count(path) < 2:
        return [], 0
    lecture = lire_pour_decoupage(path)
    if lecture.pages_ocr:
        log.info(
            "split of %s: top of %d scanned page(s) read in %.2f s",
            path.name,
            lecture.pages_ocr,
            lecture.duree_ocr,
        )
    return decouper_pages(lecture.pages, domaine), lecture.nb_pages


def _segment_name(name: str, debut: int, fin: int) -> str:
    stem, suffix = Path(name).stem, Path(name).suffix or ".pdf"
    pages = f"p. {debut}" if debut == fin else f"p. {debut}-{fin}"
    return f"{stem} ({pages}){suffix}"


def _liasse_result(
    liasse: m.Liasse, name: str, outcomes: list[tuple[m.Rapport, str]]
) -> DepotResultat:
    rapports = [r for r, _ in outcomes]
    ids = ", ".join(str(r.id) for r in rapports)
    counts = {a: sum(1 for _, x in outcomes if x == a) for a in ("cree", "remplace", "doublon")}
    action = next((a for a in ("cree", "remplace") if counts[a]), "doublon")
    if action == "doublon" and all(x == "doublon" for _, x in outcomes):
        message = f"« {name} » est déjà traité (liasse n° {liasse.id}, rapports n° {ids}) : ignoré."
    else:
        details = [
            f"{counts['cree']} créé(s)" if counts["cree"] else "",
            f"{counts['remplace']} remplacé(s) et relancé(s)" if counts["remplace"] else "",
            f"{counts['doublon']} déjà traité(s)" if counts["doublon"] else "",
        ]
        en_cours = sum(1 for _, x in outcomes if x == "en_cours")
        if en_cours:
            details.append(f"{en_cours} déjà en cours de traitement")
        message = (
            f"« {name} » découpé en {len(rapports)} diagnostics "
            f"(liasse n° {liasse.id}, rapports n° {ids}) : "
            + ", ".join(d for d in details if d)
            + "."
        )
    return DepotResultat(rapports[0], action, message, rapports=rapports, liasse=liasse)


def _redeposit_liasse(
    session: Session, liasse: m.Liasse, name: str, depose_par: str, domaine: str | None = None
) -> DepotResultat:
    """Same bundle deposited again: the rules of a known file, applied to each of its reports.
    One report still in progress refuses the whole file, as for a single report."""
    rapports = sorted(liasse.rapports, key=lambda r: r.id)
    for rapport in rapports:
        if Statut(rapport.statut) in IN_PROGRESS:
            raise DepotRefuse(
                f"« {name} » est déjà en cours de traitement "
                f"(liasse n° {liasse.id}, rapport n° {rapport.id}, "
                f"état « {LIBELLES_STATUT[Statut(rapport.statut)]} »)."
            )
    outcomes = [(r, _redeposit(session, r, name, depose_par, domaine=domaine)) for r in rapports]
    session.flush()
    return _liasse_result(liasse, name, outcomes)


def _deposit_liasse(
    session: Session,
    name: str,
    content: bytes,
    digest: str,
    path: Path,
    nb_pages: int,
    segments: list[Segment],
    depose_par: str,
    settings: Settings,
    domaine: str | None = None,
) -> DepotResultat:
    """A new bundle: the ``Liasse`` (whole PDF), then one report per segment, each with its own
    file made of its pages. A segment whose pages are already known as a report (same bytes)
    follows the rules of a known file instead of being created twice."""
    liasse = m.Liasse(
        fichier_source=name,
        chemin_stockage=str(path),
        empreinte_sha256=digest,
        nb_pages=nb_pages,
        depose_par=depose_par,
    )
    try:
        with session.begin_nested():  # concurrent deposit of the same bundle
            session.add(liasse)
            session.flush()
    except IntegrityError:
        existing = session.scalar(select(m.Liasse).where(m.Liasse.empreinte_sha256 == digest))
        if existing is None or not existing.rapports:  # pragma: no cover
            raise
        rapports = sorted(existing.rapports, key=lambda r: r.id)
        return DepotResultat(
            rapports[0],
            "doublon",
            f"« {name} » vient d'être déposé par ailleurs : ignoré.",
            rapports=rapports,
            liasse=existing,
        )
    outcomes: list[tuple[m.Rapport, str]] = []
    for seg in segments:
        part = extraire_pages(content, seg.page_debut, seg.page_fin)
        part_digest = sha256(part)
        part_name = _segment_name(name, seg.page_debut, seg.page_fin)
        type_txt = f"type « {seg.code} »" if seg.code else "type non reconnu"
        detail = (
            f"découpé depuis la liasse n° {liasse.id} (« {name} »), "
            f"pages {seg.page_debut}–{seg.page_fin}, {type_txt}"
            + (f", domaine « {domaine} »" if domaine else "")
        )
        rapport = _create_rapport(
            session,
            part_name,
            _store(part, part_digest, settings),
            part_digest,
            depose_par,
            detail,
            liasse,
            (seg.page_debut, seg.page_fin),
            domaine,
        )
        if rapport is not None:
            outcomes.append((rapport, "cree"))
            continue
        known = session.scalar(
            select(m.Rapport)
            .where(m.Rapport.empreinte_sha256 == part_digest)
            .execution_options(populate_existing=True)
        )
        assert known is not None
        outcomes.append((known, _redeposit(session, known, part_name, depose_par, False, domaine)))
    session.flush()
    return _liasse_result(liasse, name, outcomes)


def deposit(
    session: Session,
    filename: str,
    content: bytes,
    depose_par: str,
    settings: Settings,
    domaine: str | None = None,
) -> DepotResultat:
    """Register a PDF or .docx document. The caller commits the session.

    A PDF holding several diagnostics (``decouper_pages`` finds 2 segments or more) becomes a
    ``Liasse`` and one report per diagnostic; any other file stays one report. ``domaine``
    (optional, a registered domain code) is the depositor's choice (module docstring)."""
    check_domain(domaine)
    name = Path(filename).name or "rapport.pdf"
    reason = refusal_reason(name, content)
    if reason is not None:
        raise DepotRefuse(reason)
    fmt = detect_format(content) or "pdf"
    if len(content) > MAX_SIZE:
        raise DepotRefuse(f"« {name} » dépasse {MAX_SIZE // (1024 * 1024)} Mo")
    reason = trop_volumineux(name, content, fmt)
    if reason is not None:
        raise DepotRefuse(reason)
    digest = sha256(content)

    liasse = session.scalar(
        select(m.Liasse)
        .where(m.Liasse.empreinte_sha256 == digest)
        .execution_options(populate_existing=True)
    )
    if liasse is not None and liasse.rapports:
        return _redeposit_liasse(session, liasse, name, depose_par, domaine)

    known = session.scalar(
        select(m.Rapport)
        .where(m.Rapport.empreinte_sha256 == digest)
        .execution_options(populate_existing=True)
    )
    if known is None and fmt == "pdf":
        path = _store(content, digest, settings, fmt)
        segments, nb_pages = _split(path, domaine)
        if len(segments) >= 2:
            return _deposit_liasse(
                session,
                name,
                content,
                digest,
                path,
                nb_pages,
                segments,
                depose_par,
                settings,
                domaine,
            )
    if known is None:
        known = session.scalar(
            select(m.Rapport)
            .where(
                m.Rapport.fichier_source == name,
                m.Rapport.liasse_id.is_(None),
                m.Rapport.statut.in_([x.value for x in REPLACEABLE]),
            )
            .order_by(m.Rapport.id.desc())
            .execution_options(populate_existing=True)
        )
        if known is not None:  # new version of a file under review
            known.empreinte_sha256 = digest
            known.chemin_stockage = str(_store(content, digest, settings, fmt))

    if known is not None:
        statut = Statut(known.statut)
        action = _redeposit(session, known, name, depose_par, domaine=domaine)
        session.flush()
        if action == "remplace":
            etat = {
                Statut.REVIEW_REQUIRED: "en revue",
                Statut.REJECTED: "rejeté",
                Statut.ERROR: "en erreur",
            }[statut]
            return DepotResultat(
                known, "remplace", f"« {name} » était {etat} : remplacé et relancé."
            )
        return DepotResultat(
            known, "doublon", f"« {name} » est déjà traité (rapport n° {known.id}) : ignoré."
        )

    rapport = _create_rapport(
        session,
        name,
        _store(content, digest, settings, fmt),
        digest,
        depose_par,
        f"dépôt de « {name} »" + (f", domaine « {domaine} »" if domaine else ""),
        domaine=domaine,
    )
    if rapport is None:
        existing = session.scalar(select(m.Rapport).where(m.Rapport.empreinte_sha256 == digest))
        if existing is None:  # pragma: no cover
            raise RuntimeError("empreinte en conflit sans rapport")
        return DepotResultat(
            existing, "doublon", f"« {name} » vient d'être déposé par ailleurs : ignoré."
        )
    return DepotResultat(rapport, "cree", f"« {name} » déposé (rapport n° {rapport.id}).")


def _already_registered(session: Session, content: bytes) -> bool:
    digest = sha256(content)
    return (
        session.scalar(select(m.Rapport.id).where(m.Rapport.empreinte_sha256 == digest)) is not None
        or session.scalar(select(m.Liasse.id).where(m.Liasse.empreinte_sha256 == digest))
        is not None
    )


# Sub-folders of the watched folder (and of each domain folder) where files are put away.
DONE_DIR, REFUSED_DIR = "traites", "refuses"
_warned_folders: set[Path] = set()  # unknown sub-folders already logged (once per process)


def scan_inbox(session_factory: sessionmaker[Session], settings: Settings) -> list[str]:
    """Deposit every PDF and .docx of the watched folder, then move it to traites/ or refuses/.

    Files at the root keep the automatic detection of the domain; files in ``inbox/<domaine>/``
    (a registered domain code) are deposited with that domain and put away in that folder's own
    traites/ and refuses/. Any other sub-folder is left alone (logged once).
    An old ``.doc`` is picked up only to be refused, with its reason written next to it."""
    from diagbase.domaines import DOMAINES

    inbox = settings.inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    messages = _scan_folder(session_factory, settings, inbox, None)
    for folder in sorted(p for p in inbox.iterdir() if p.is_dir()):
        if folder.name in (DONE_DIR, REFUSED_DIR):
            continue
        if folder.name in DOMAINES:
            messages += _scan_folder(session_factory, settings, folder, folder.name)
        elif folder not in _warned_folders:
            _warned_folders.add(folder)
            log.warning(
                "watched folder: « %s » is not a domain (%s), ignored", folder, ", ".join(DOMAINES)
            )
    return messages


def _scan_folder(
    session_factory: sessionmaker[Session],
    settings: Settings,
    folder: Path,
    domaine: str | None,
) -> list[str]:
    """Deposit the files of one folder of the watched folder (see :func:`scan_inbox`)."""
    done, refused = folder / DONE_DIR, folder / REFUSED_DIR
    messages: list[str] = []
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in WATCHED_SUFFIXES:
            continue
        content = path.read_bytes()
        with session_factory() as session:
            try:
                res = deposit(session, path.name, content, "dossier-surveille", settings, domaine)
                session.commit()
                messages.append(res.message)
                dest = done
            except DepotRefuse as exc:
                session.rollback()
                if _already_registered(session, content):
                    # Stopped after the deposit was committed but before the file was moved:
                    # on restart the file is simply put away, not refused.
                    messages.append(f"« {path.name} » déjà enregistré : rangé.")
                    done.mkdir(exist_ok=True)
                    shutil.move(str(path), done / path.name)
                    continue
                messages.append(str(exc))
                dest = refused
                refused.mkdir(exist_ok=True)
                (refused / f"{path.name}.motif.txt").write_text(str(exc), encoding="utf-8")
        dest.mkdir(exist_ok=True)
        shutil.move(str(path), dest / path.name)
    return messages


def archive_committed(session: Session, settings: Settings, acteur: str) -> int:
    """COMMITTED -> ARCHIVED. The state is committed first, then the PDF is moved: a crash in
    between leaves an archived report whose file is still in storage (path kept valid)."""
    settings.archive_dir.mkdir(parents=True, exist_ok=True)
    rapports = session.scalars(
        select(m.Rapport).where(m.Rapport.statut == Statut.COMMITTED.value)
    ).all()
    moves: list[tuple[int, Path]] = []
    for rapport in rapports:
        transition(session, rapport, Statut.ARCHIVED, acteur, "archivage")
        moves.append((rapport.id, Path(rapport.chemin_stockage)))
    session.commit()
    for rid, src in moves:
        if not src.exists():
            continue
        dest = settings.archive_dir / src.name
        shutil.copy2(src, dest)
        archived = session.get(m.Rapport, rid)
        assert archived is not None
        archived.chemin_stockage = str(dest)
        session.commit()
        if not session.scalar(
            select(m.Rapport.id).where(m.Rapport.chemin_stockage == str(src), m.Rapport.id != rid)
        ):
            src.unlink(missing_ok=True)
    return len(moves)
