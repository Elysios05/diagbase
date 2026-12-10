"""Deposit of a PDF or Word (.docx) document, by API or watched folder (SPEC §4).

The format is checked on the content, never on the file name (see ``detect_format``).

Rules for a file already known (same SHA-256, or same file name while under review):
- under review (REVIEW_REQUIRED) -> replaced and reset (counters, extraction, decisions);
- in progress -> refused;
- finished (COMMITTED, ARCHIVED, REJECTED) -> de-duplicated by fingerprint.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase.config import Settings
from diagbase.models import Statut
from diagbase.pipeline.states import IN_PROGRESS, REPLACEABLE, TERMINAL, journal, transition

PDF_MAGIC = b"%PDF-"
OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")  # Word 97-2003 (.doc) and other old Office files
MAX_SIZE = 50 * 1024 * 1024
WATCHED_SUFFIXES = {".pdf", ".docx", ".doc"}  # .doc is picked up only to be refused with a reason
ACCEPTED_FORMATS = {"pdf": "PDF", "docx": "Word (.docx)"}


class DepotRefuse(ValueError):
    pass


@dataclass
class DepotResultat:
    rapport: m.Rapport
    action: str  # "cree" | "remplace" | "doublon"
    message: str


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


def deposit(
    session: Session, filename: str, content: bytes, depose_par: str, settings: Settings
) -> DepotResultat:
    """Register a PDF or .docx document. The caller commits the session."""
    name = Path(filename).name or "rapport.pdf"
    reason = refusal_reason(name, content)
    if reason is not None:
        raise DepotRefuse(reason)
    fmt = detect_format(content) or "pdf"
    if len(content) > MAX_SIZE:
        raise DepotRefuse(f"« {name} » dépasse {MAX_SIZE // (1024 * 1024)} Mo")
    digest = sha256(content)

    known = session.scalar(
        select(m.Rapport)
        .where(m.Rapport.empreinte_sha256 == digest)
        .execution_options(populate_existing=True)
    )
    if known is None:
        known = session.scalar(
            select(m.Rapport)
            .where(
                m.Rapport.fichier_source == name,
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
        if statut in REPLACEABLE:
            _reset(known)
            known.depose_par = depose_par
            known.fichier_source = name
            transition(
                session, known, Statut.DISCOVERED, depose_par, f"« {name} » redéposé : réinitialisé"
            )
            session.flush()
            etat = {
                Statut.REVIEW_REQUIRED: "en revue",
                Statut.REJECTED: "rejeté",
                Statut.ERROR: "en erreur",
            }[statut]
            return DepotResultat(
                known, "remplace", f"« {name} » était {etat} : remplacé et relancé."
            )
        if statut in IN_PROGRESS:
            raise DepotRefuse(
                f"« {name} » est déjà en cours de traitement "
                f"(rapport n° {known.id}, état {statut})."
            )
        assert statut in TERMINAL
        journal(session, known.id, "doublon", depose_par, f"« {name} » déjà connu (empreinte)")
        session.flush()
        return DepotResultat(
            known, "doublon", f"« {name} » est déjà traité (rapport n° {known.id}) : ignoré."
        )

    rapport = m.Rapport(
        fichier_source=name,
        chemin_stockage=str(_store(content, digest, settings, fmt)),
        empreinte_sha256=digest,
        depose_par=depose_par,
        statut=Statut.DISCOVERED.value,
        neutralisations=[],
    )
    try:
        with session.begin_nested():  # concurrent deposit of the same content
            session.add(rapport)
            session.flush()
    except IntegrityError:
        existing = session.scalar(select(m.Rapport).where(m.Rapport.empreinte_sha256 == digest))
        if existing is None:  # pragma: no cover
            raise
        return DepotResultat(
            existing, "doublon", f"« {name} » vient d'être déposé par ailleurs : ignoré."
        )
    session.add(
        m.Journal(
            rapport_id=rapport.id,
            evenement="depot",
            etat_avant=None,
            etat_apres=Statut.DISCOVERED.value,
            acteur=depose_par,
            detail=f"dépôt de « {name} »",
        )
    )
    session.flush()
    return DepotResultat(rapport, "cree", f"« {name} » déposé (rapport n° {rapport.id}).")


def _already_registered(session: Session, content: bytes) -> bool:
    digest = sha256(content)
    return (
        session.scalar(select(m.Rapport.id).where(m.Rapport.empreinte_sha256 == digest)) is not None
    )


def scan_inbox(session_factory: sessionmaker[Session], settings: Settings) -> list[str]:
    """Deposit every PDF and .docx of the watched folder, then move it to traites/ or refuses/.

    An old ``.doc`` is picked up only to be refused, with its reason written next to it."""
    inbox = settings.inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    done, refused = inbox / "traites", inbox / "refuses"
    messages: list[str] = []
    for path in sorted(inbox.iterdir()):
        if not path.is_file() or path.suffix.lower() not in WATCHED_SUFFIXES:
            continue
        content = path.read_bytes()
        with session_factory() as session:
            try:
                res = deposit(session, path.name, content, "dossier-surveille", settings)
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
