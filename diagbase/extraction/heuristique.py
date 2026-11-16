"""Deterministic rule-based extractor used by the ``mock`` provider (no network, no key).

It reads the text produced by :mod:`diagbase.extraction.pdftext` (text layer or OCR) and
follows the same absolute rules as the AI: ``null`` when absent, numbers copied with their
written unit, no verdict deduced, controlled vocabularies or ``AUTRE: …``. It knows the
label vocabulary of the synthetic demo documents, plus tolerance for OCR noise.
"""

from __future__ import annotations

import re
from typing import Any

from diagbase.normalisation import strip_accents
from diagbase.referentiel import TypeDiagnostic

MOIS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}

# field -> labels (longest first is enforced at runtime)
LABELS: dict[str, list[str]] = {
    "adresse": ["Adresse du bien", "Localisation", "Adr."],
    "code_postal": ["Code postal", "CP"],
    "ville": ["Commune", "Ville"],
    "type_bien": ["Type de bien", "Nature du bien", "Typ."],
    "annee": ["Année de construction", "Constr."],
    "surface": ["Surface habitable", "Superficie", "Surf."],
    "lot": ["N° de lot", "Lot"],
    "cadastre": ["Référence cadastrale", "Cadastre"],
    "raison_sociale": ["Raison sociale", "Société", "Diag."],
    "operateur": ["Opérateur", "Technicien", "Op."],
    "certification": ["N° de certification", "Certificat n°", "Cert."],
    "organisme": ["Organisme certificateur", "Certifié par"],
    "date_visite": ["Date de visite", "Visite effectuée le", "Visite"],
    "date_rapport": ["Date du rapport", "Rapport émis le", "Rapp."],
    "conso": [
        "Consommation énergétique (énergie primaire)",
        "Consommation énergie primaire",
        "Conso. EP",
    ],
    "classe_energie": ["Classe énergie", "Étiquette énergie", "Cl. én."],
    "emissions": ["Émissions de gaz à effet de serre", "Émissions GES", "Émis. GES"],
    "classe_ges": ["Classe GES", "Étiquette climat", "Cl. GES"],
    "conclusion_amiante": ["Résultat du repérage", "Conclusion", "Concl."],
    "cmax": ["Concentration maximale mesurée", "Concentration maximale", "Cmax"],
    "nb_ud": ["Nombre d'unités de diagnostic", "Unités de diagnostic", "Nb UD"],
    "seuil_plomb": ["Plomb au-delà du seuil de 1 mg/cm²", "Dépassement du seuil (1 mg/cm²)"],
    "conclusion_termites": ["Résultat du constat"],
    "zone_sismicite": ["Zone de sismicité", "Sism."],
    "radon": ["Potentiel radon", "Radon"],
    "carrez": ["Superficie privative (loi Carrez)", "Superficie loi Carrez", "Carrez"],
    "hors_carrez": ["Surfaces non prises en compte", "Surfaces exclues", "Hors Carrez"],
}

RESULTATS = {
    "conforme": "CONFORME",
    "c": "CONFORME",
    "anomalie": "ANOMALIE",
    "a": "ANOMALIE",
    "à": "ANOMALIE",
    "anomalie constatee": "ANOMALIE",
    "non verifiable": "NON_VERIFIABLE",
    "nv": "NON_VERIFIABLE",
}
PRESENCE = {
    "presence": "PRESENCE",
    "pres.": "PRESENCE",
    "pres": "PRESENCE",
    "absence": "ABSENCE",
    "abs.": "ABSENCE",
    "abs": "ABSENCE",
}


def fold(text: str) -> str:
    return strip_accents(text).lower().strip()


def clean_ocr(text: str) -> str:
    t = re.sub(r"\bm(?:°\?|2\?|°|\?|\*)(?![A-Za-z0-9])", "m²", text)
    t = re.sub(r"\bcm(?:°\?|2\?|°|\?)(?![A-Za-z0-9])", "cm²", t)
    t = re.sub(r"\bug/cm", "µg/cm", t)
    t = t.replace("’", "'").replace("‘", "'")
    return t


def parse_mesure(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    m = re.search(r"([+-]?\d[\d\s ]*(?:[.,]\d+)?)\s*([^\s|]*(?:\s?[^\s|]*)?)", raw.strip())
    if not m:
        return None
    number = m.group(1).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        valeur = float(number)
    except ValueError:
        return None
    unite = m.group(2).strip().rstrip(".,;") or None
    if unite and not re.search(r"[a-zA-Zµ²]", unite):
        unite = None
    return {"valeur": valeur, "unite": unite}


def parse_date(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", raw)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})(?:er)?\s+([A-Za-zéûÉÛ]+)\s+(\d{4})", raw)
    if m and fold(m.group(2)) in MOIS:
        return f"{m.group(3)}-{MOIS[fold(m.group(2))]:02d}-{int(m.group(1)):02d}"
    return None


def parse_type_bien(raw: str | None) -> str | None:
    if not raw:
        return None
    f = re.sub(r"^[^a-z]+", "", fold(raw))
    if f.startswith("app"):
        return "APPARTEMENT"
    if f.startswith("maison"):
        return "MAISON"
    if f.startswith("local"):
        return "LOCAL"
    if f.startswith("immeuble"):
        return "IMMEUBLE"
    return f"AUTRE: {raw.strip()}"


def _classe(raw: str | None) -> str | None:
    if not raw:
        return None
    m = re.match(r"\s*([A-G])\b", raw)
    return m.group(1) if m else f"AUTRE: {raw.strip()}"


PUNCT_ONLY = re.compile(r"^[\W_]*$")


def normalize_code(raw: str, letters: str) -> str | None:
    """« Go01 », « RO1 », « -G04. », « E 03 » -> « G01 », « R01 », « G04 », « E03 »."""
    m = re.match(rf"^[\W_]*([{letters}])\s*([0-9oOIl|]{{1,3}})[\W_]*$", raw.strip())
    if not m:
        return None
    digits = m.group(2).translate(str.maketrans("oOIl|", "00111"))
    digits = digits[-2:].rjust(2, "0")
    return f"{m.group(1)}{digits}"


def split_row(line: str, letters: str) -> tuple[str, list[str]] | None:
    """A grid row: (code, cleaned cells after the code), tolerant to OCR border noise."""
    cells = [c.strip(" .:-;'\"") for c in line.split("|")]
    if not cells:
        return None
    first = cells[0]
    code = normalize_code(first, letters)
    rest = cells[1:]
    if code is None:  # code glued to the label: « RO1 Inondation »
        m = re.match(rf"^([\W_]*[{letters}]\s*[0-9oOIl]{{1,3}})[\W_]*\s+(.+)$", first)
        if not m or normalize_code(m.group(1), letters) is None:
            return None
        code = normalize_code(m.group(1), letters)
        rest = [m.group(2), *rest]
    assert code is not None
    return code, rest


def _resultat_point(raw: str) -> str | None:
    key = fold(raw).rstrip(".")
    if key in RESULTATS:
        return RESULTATS[key]
    return f"AUTRE: {raw.strip()}" if raw.strip() else None


COMPACT_ONLY = {
    "Adr.",
    "CP",
    "Typ.",
    "Constr.",
    "Surf.",
    "Diag.",
    "Op.",
    "Cert.",
    "Visite",
    "Rapp.",
    "Conso. EP",
    "Cl. én.",
    "Émis. GES",
    "Cl. GES",
    "Concl.",
    "Cmax",
    "Nb UD",
}


def _merge_wrapped(lines: list[str]) -> list[str]:
    """Narrative bullets wrap over several lines: glue the continuation back."""
    out: list[str] = []
    for line in lines:
        if (
            out
            and out[-1].startswith(("– ", "- "))
            and not line.startswith(("– ", "- ", "[page", "Document fictif"))
            and not out[-1].rstrip().endswith(".")
        ) or (out and out[-1].startswith(("– ", "- ")) and line[:1].islower()):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return out


class Document:
    """Key/value view of the text, built from three label conventions."""

    def __init__(self, texte: str) -> None:
        self.texte = clean_ocr(texte)
        self.lines = _merge_wrapped([ln.strip() for ln in self.texte.splitlines() if ln.strip()])
        self.flat = re.sub(r"\s+", " ", self.texte)
        self.kv: dict[str, str] = {}
        self.source_line: dict[str, str] = {}
        labels = sorted(
            ((lab, f) for f, labs in LABELS.items() for lab in labs), key=lambda x: -len(x[0])
        )
        for line in self.lines:
            if "|" in line and ":" in line:  # compact « Abbr.: value | Abbr.: value »
                for seg in line.split("|"):
                    self._match(seg.strip(), labels, line, require_colon=True)
                continue
            leader = re.sub(r"\s*\.{3,}\s*", " :: ", line)
            self._match(leader, labels, line, require_colon=False)

    def _match(
        self, seg: str, labels: list[tuple[str, str]], line: str, require_colon: bool
    ) -> None:
        for label, field in labels:
            if not seg.startswith(label):
                continue
            rest = seg[len(label) :]
            sep = re.match(r"^\s*(::|:)?\s*", rest)
            assert sep is not None
            if (require_colon or label in COMPACT_ONLY) and not sep.group(1):
                continue
            if not sep.group(0) and rest[:1].isalnum():
                continue  # « Lot » must not match « Localisation »
            value = rest[sep.end() :].strip(" :|")
            if value and field not in self.kv:
                self.kv[field] = value
                self.source_line[field] = line
            return

    def get(self, field: str) -> str | None:
        return self.kv.get(field)

    def search(self, pattern: str, flags: int = re.IGNORECASE) -> re.Match[str] | None:
        return re.search(pattern, self.flat, flags)

    def line_with(self, needle: str) -> str | None:
        n = fold(needle)
        return next((ln for ln in self.lines if n in fold(ln)), None)


def extract(texte: str, code: TypeDiagnostic) -> dict[str, Any]:
    doc = Document(texte)
    alertes: list[str] = []
    narr = doc.search(r"Le présent rapport est établi par")

    def pick(field: str, pattern: str | None = None, group: int = 1) -> str | None:
        v = doc.get(field)
        if v is None and pattern:
            m = doc.search(pattern)
            v = m.group(group).strip() if m else None
        return v

    adresse = pick("adresse")
    code_postal = pick("code_postal")
    ville = pick("ville")
    situe = doc.search(r"Il est situé au (.+?), (\d{5}) ([^.]+?)\.(?: |$)")
    if situe and not adresse:
        adresse, code_postal, ville = (situe.group(i).strip() for i in (1, 2, 3))
    if code_postal:
        m = re.search(r"\d{5}", code_postal)
        code_postal = m.group(0) if m else code_postal
    type_raw = pick("type_bien")
    if type_raw is None and narr:
        m = doc.search(
            r"Le bien examiné est (un appartement|une maison individuelle|un local commercial)"
        )
        type_raw = m.group(1).split(" ", 1)[1] if m else None
    annee = pick("annee", r"construite? en (\d{4})")
    surface = pick("surface", r"surface habitable de ([\d\s,.]+\s?m\S*)")
    lot = pick("lot", r"lot n° ([^\s,.]+)")
    cadastre = pick("cadastre", r"Parcelle cadastrale : ([^.]+?)\.(?: |$)")
    raison = pick("raison_sociale", r"établi par (.+?), représenté")
    operateur = pick("operateur", r"représenté par (.+?), opérateur")
    certif = pick("certification", r"sous le numéro (\S+?) par")
    organisme = pick("organisme", r"par l'organisme (.+?)\.(?: |$)")
    visite = pick("date_visite", r"La visite a eu lieu le (.+?)\.")
    rapport = pick("date_rapport", r"Rapport rédigé le (.+?)\.")

    if certif:
        certif = certif.split()[0].strip(" .:|")

    payload: dict[str, Any] = {
        "type_diagnostic": code.value,
        "bien": {
            "adresse": adresse,
            "code_postal": code_postal,
            "ville": ville,
            "type_bien": parse_type_bien(type_raw),
            "annee_construction": int(annee[:4]) if annee and annee[:4].isdigit() else None,
            "surface": parse_mesure(surface),
            "lot": lot.split()[0] if lot else None,
            "reference_cadastrale": cadastre,
        },
        "diagnostiqueur": {
            "raison_sociale": raison,
            "nom_operateur": operateur,
            "numero_certification": certif,
            "organisme_certificateur": organisme,
        },
        "date_visite": parse_date(visite),
        "date_rapport": parse_date(rapport),
    }
    extrait: str | None = None
    if code is TypeDiagnostic.DPE:
        payload["resultat"], extrait = _dpe(doc)
    elif code is TypeDiagnostic.AMIANTE:
        payload["resultat"], extrait = _amiante(doc)
    elif code is TypeDiagnostic.PLOMB:
        payload["resultat"], extrait = _plomb(doc)
    elif code in (TypeDiagnostic.ELECTRICITE, TypeDiagnostic.GAZ):
        payload["resultat"], extrait = _points(
            doc, "E" if code is TypeDiagnostic.ELECTRICITE else "G"
        )
    elif code is TypeDiagnostic.TERMITES:
        payload["resultat"], extrait = _termites(doc)
    elif code is TypeDiagnostic.ERP:
        payload["resultat"], extrait = _erp(doc)
    elif code is TypeDiagnostic.CARREZ:
        payload["resultat"], extrait = _carrez(doc)

    for path, value in (
        ("bien.adresse", adresse),
        ("date_visite", payload["date_visite"]),
        ("diagnostiqueur.numero_certification", certif),
    ):
        if not value:
            alertes.append(f"champ attendu introuvable : {path}")
    payload["extrait_justificatif"] = extrait or (doc.lines[0] if doc.lines else "")
    payload["alertes"] = alertes
    return payload


def _dpe(doc: Document) -> tuple[dict[str, Any], str | None]:
    conso = doc.get("conso")
    ce = doc.get("classe_energie")
    em = doc.get("emissions")
    cg = doc.get("classe_ges")
    if conso is None:
        m = doc.search(r"s'élève à (.+?), ce qui correspond")
        conso = m.group(1) if m else None
    if ce is None:
        m = doc.search(r"classe énergie ([A-G])\b")
        ce = m.group(1) if m else None
    if em is None:
        m = doc.search(r"estimées à (.+?), soit")
        em = m.group(1) if m else None
    if cg is None:
        m = doc.search(r"classe GES ([A-G])\b")
        cg = m.group(1) if m else None
    extrait = doc.source_line.get("classe_energie") or doc.line_with("classe énergie")
    return {
        "classe_energie": _classe(ce),
        "classe_ges": _classe(cg),
        "consommation_energie": parse_mesure(conso),
        "emissions_ges": parse_mesure(em),
    }, extrait


def _amiante(doc: Document) -> tuple[dict[str, Any], str | None]:
    concl = doc.get("conclusion_amiante")
    presence: str | None = None
    extrait = doc.source_line.get("conclusion_amiante")
    if concl and not fold(concl).startswith("il "):
        f = fold(concl)
        presence = (
            "PRESENCE"
            if f.startswith("presence")
            else "ABSENCE"
            if f.startswith("absence")
            else None
        )
    else:
        m = doc.search(r"Conclusion : il (n'a pas été|a été) repéré")
        if m:
            presence = "ABSENCE" if "pas" in m.group(1) else "PRESENCE"
            extrait = doc.line_with("Conclusion :")
    materiaux: list[dict[str, Any]] = []
    in_grid = False
    for line in doc.lines:
        cells = [c.strip() for c in line.split("|")]
        if fold(cells[0]) in ("materiau", "mat."):
            in_grid = True
            continue
        if in_grid and len(cells) >= 3:
            materiaux.append(
                {
                    "materiau": cells[0],
                    "localisation": cells[1] or None,
                    "resultat": PRESENCE.get(
                        fold(cells[2]), f"AUTRE: {cells[2]}" if cells[2] else None
                    ),
                }
            )
            continue
        in_grid = False
        m = re.match(r"^(.+?) \(([^)]+)\)\s*(?:\.{3,}|::)?\s*(PRÉSENCE|ABSENCE|PRESENCE)$", line)
        if m:
            materiaux.append(
                {
                    "materiau": m.group(1).strip(),
                    "localisation": m.group(2),
                    "resultat": PRESENCE[fold(m.group(3))],
                }
            )
            continue
        m = re.match(r"^(?![–-] )([A-ZÉ][^|:]+?)[\s|.]+(Prés\.|Abs\.|Présence|Absence)$", line)
        if m and not fold(line).startswith(("concl", "conclusion", "mat")):
            materiaux.append(
                {
                    "materiau": m.group(1).strip(" .|"),
                    "localisation": None,
                    "resultat": PRESENCE[fold(m.group(2))],
                }
            )
            continue
        m = re.match(r"^[–-] (.+?) - (.+?) : (présence|absence) d'amiante", line)
        if m:
            materiaux.append(
                {
                    "materiau": m.group(1).strip(),
                    "localisation": m.group(2).strip(),
                    "resultat": PRESENCE[fold(m.group(3))],
                }
            )
    return {"presence_amiante": presence, "materiaux": materiaux}, extrait


def _plomb(doc: Document) -> tuple[dict[str, Any], str | None]:
    cmax = doc.get("cmax")
    nb = doc.get("nb_ud")
    seuil = doc.get("seuil_plomb")
    extrait = doc.source_line.get("cmax")
    if cmax is None:
        m = doc.search(r"concentration maximale relevée est de (.+?)\.(?: |$)")
        cmax = m.group(1) if m else None
        extrait = m.group(0) if m else None
    if nb is None:
        m = doc.search(r"Sur (\d+) unités de diagnostic")
        nb = m.group(1) if m else None
    presence = None
    if seuil:
        presence = {"oui": "PRESENCE", "non": "ABSENCE"}.get(fold(seuil))
    elif doc.search(r"Des revêtements contenant du plomb au-delà"):
        presence = "PRESENCE"
    elif doc.search(r"Aucun revêtement ne présente de concentration au-delà"):
        presence = "ABSENCE"
    nb_int = int(re.sub(r"\D", "", nb)) if nb and re.sub(r"\D", "", nb) else None
    return {
        "concentration_max": parse_mesure(cmax),
        "nombre_unites_diagnostiquees": nb_int,
        "presence_plomb": presence,
    }, extrait


RESULT_WORDS = (
    r"(CONFORME|ANOMALIE|NON VÉRIFIABLE|NON VERIFIABLE|Conforme|Anomalie|Non vérifiable|NV|C|A|À)"
)


def _points(doc: Document, prefix: str) -> tuple[dict[str, Any], str | None]:
    points: list[dict[str, Any]] = []
    code_re = rf"{prefix}\s?\d{{2}}"
    lines = doc.lines
    for i, line in enumerate(lines):
        row = split_row(line, prefix) if "|" in line else None
        if row is not None:  # grid row (text layer or OCR)
            point = _grid_point(row)
            if point is not None:
                points.append(point)
                continue
        m = re.match(
            rf"^[–-] ({code_re}) - (.+?) : (conforme|anomalie constatée|non vérifiable)"
            r"(?: \(localisation : ([^)]+)\))?\.(?: Observation : (.+?)\.)?$",
            line,
        )
        if m:
            points.append(
                {
                    "code": m.group(1),
                    "libelle": m.group(2),
                    "resultat": _resultat_point(m.group(3)),
                    "localisation": m.group(4),
                    "commentaire": m.group(5),
                }
            )
            continue
        m = re.match(
            rf"^({code_re})\s+(.+?)\s*(?:\.{{3,}}|::)\s*(CONFORME|ANOMALIE|NON VÉRIFIABLE)$", line
        )
        if m:
            loc = obs = None
            if i + 1 < len(lines):
                nxt = lines[i + 1]
                m2 = re.match(
                    r"^(?:Localisation : (.+?))?(?:\s*-\s*)?(?:Observation : (.+))?$", nxt
                )
                if m2 and (nxt.startswith("Localisation :") or nxt.startswith("Observation :")):
                    loc = m2.group(1).strip() if m2.group(1) else None
                    obs = m2.group(2).strip() if m2.group(2) else None
            points.append(
                {
                    "code": m.group(1),
                    "libelle": m.group(2).strip(),
                    "resultat": _resultat_point(m.group(3)),
                    "localisation": loc,
                    "commentaire": obs,
                }
            )
            continue
        # OCR fallback: « E03 Libellé … NV Salle de bains Partie non accessible »
        m = re.match(rf"^({code_re})[\s|.]+(.+?)[\s|]+{RESULT_WORDS}(?:[\s|]+(.*))?$", line)
        if m:
            reste = (m.group(4) or "").strip(" |") or None
            points.append(
                {
                    "code": m.group(1).replace(" ", ""),
                    "libelle": m.group(2).strip(" |."),
                    "resultat": _resultat_point(m.group(3)),
                    "localisation": reste,
                    "commentaire": None,
                }
            )
    extrait = next(
        (
            ln
            for ln in lines
            if re.search(r"anomalie|\| A\b", ln, re.IGNORECASE) and re.search(code_re, ln)
        ),
        next((ln for ln in lines if re.match(code_re, ln)), None),
    )
    return {"points_controle": points}, extrait


def _termites(doc: Document) -> tuple[dict[str, Any], str | None]:
    concl = doc.get("conclusion_termites") or doc.get("conclusion_amiante")
    presence: str | None = None
    extrait = doc.source_line.get("conclusion_termites") or doc.source_line.get(
        "conclusion_amiante"
    )
    if concl and not fold(concl).startswith("il "):
        f = fold(concl)
        presence = (
            "PRESENCE"
            if f.startswith("presence")
            else "ABSENCE"
            if f.startswith("absence")
            else None
        )
    else:
        m = doc.search(r"Conclusion : il (n'a pas été|a été) repéré")
        if m:
            presence = "ABSENCE" if "pas" in m.group(1) else "PRESENCE"
            extrait = doc.line_with("Conclusion :")
    return {"presence_termites": presence}, extrait


EXPO = {
    "expose": "PRESENCE",
    "oui": "PRESENCE",
    "bien expose": "PRESENCE",
    "non expose": "ABSENCE",
    "non": "ABSENCE",
    "bien non expose": "ABSENCE",
}


def _int_or_none(raw: str | None) -> int | None:
    m = re.search(r"\d", raw or "")
    return int(m.group(0)) if m else None


EXPO_RE = re.compile(r"(?:\.{3,}|::|\s|^)(non exposé|exposé|oui|non)\s*$", re.IGNORECASE)


def _erp_row(row: tuple[str, list[str]]) -> dict[str, Any] | None:
    code, cells = row
    text = " | ".join(c for c in cells if not PUNCT_ONLY.match(c))
    flat = re.sub(r"\s*\|\s*", " ", text).strip()
    m = EXPO_RE.search(flat)
    if not m:
        return None
    libelle = flat[: m.start()].strip(" .:|") or None
    return {"code": code, "libelle": libelle, "exposition": EXPO[fold(m.group(1))]}


def _erp(doc: Document) -> tuple[dict[str, Any], str | None]:
    zone = _int_or_none(doc.get("zone_sismicite"))
    radon = _int_or_none(doc.get("radon"))
    if zone is None:
        m = doc.search(r"zone de sismicité (\d)")
        zone = int(m.group(1)) if m else None
    if radon is None:
        m = doc.search(r"potentiel radon de niveau (\d)")
        radon = int(m.group(1)) if m else None
    risques: list[dict[str, Any]] = []
    for line in doc.lines:
        row = None if line.startswith(("– ", "- ")) else split_row(line, "R")
        if row is not None:
            risque = _erp_row(row)
            if risque is not None:
                risques.append(risque)
                continue
        m = re.match(r"^[–-] (R\d{2}) - (.+?) : (bien exposé|bien non exposé)\.?$", line)
        if m:
            risques.append(
                {"code": m.group(1), "libelle": m.group(2), "exposition": EXPO[fold(m.group(3))]}
            )
            continue
        m = re.match(
            r"^(R\s?\d{2})[\s|.]+(.+?)[\s|.]*(?:\.{3,}|::)?\s*"
            r"(NON EXPOSÉ|EXPOSÉ|Non exposé|Exposé|Oui|Non)$",
            line,
        )
        if m:
            risques.append(
                {
                    "code": m.group(1).replace(" ", ""),
                    "libelle": m.group(2).strip(" .|"),
                    "exposition": EXPO[fold(m.group(3))],
                }
            )
    extrait = doc.source_line.get("zone_sismicite") or doc.line_with("zone de sismicité")
    return {"risques": risques, "zone_sismicite": zone, "potentiel_radon": radon}, extrait


def _carrez(doc: Document) -> tuple[dict[str, Any], str | None]:
    carrez = doc.get("carrez")
    hors = doc.get("hors_carrez")
    extrait = doc.source_line.get("carrez")
    if carrez is None:
        m = doc.search(r"loi Carrez s'élève à (.+?)\.(?: |$)")
        carrez = m.group(1) if m else None
        extrait = m.group(0) if m else None
    if hors is None:
        m = doc.search(r"non prises en compte représentent (.+?)\.(?: |$)")
        hors = m.group(1) if m else None
    return {
        "surface_carrez": parse_mesure(carrez),
        "surface_hors_carrez": parse_mesure(hors),
    }, extrait


def _grid_point(row: tuple[str, list[str]]) -> dict[str, Any] | None:
    """Code | libellé | résultat | localisation | observation, cells located by content:
    the result is the first cell in the controlled vocabulary; empty / noise cells from the
    table borders are ignored, but the original column index separates location from
    observation when only one of them is filled."""
    code, cells = row
    idx = next((i for i, c in enumerate(cells) if fold(c).rstrip(".") in RESULTATS), None)
    if idx is None:
        return None
    libelle = " ".join(c for c in cells[:idx] if not PUNCT_ONLY.match(c)).strip() or None
    after = [(j, c) for j, c in enumerate(cells[idx + 1 :]) if not PUNCT_ONLY.match(c)]
    loc = obs = None
    if len(after) >= 2:
        loc, obs = after[0][1], " ".join(c for _, c in after[1:])
    elif len(after) == 1:
        j, c = after[0]
        if j >= 1:
            obs = c
        else:
            loc = c
    return {
        "code": code,
        "libelle": libelle,
        "resultat": _resultat_point(cells[idx]),
        "localisation": loc,
        "commentaire": obs,
    }
