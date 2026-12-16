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
    "classe_energie": ["Classe énergie", "Étiquette énergie", "Cl. én.", "Cl. én"],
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
    t = re.sub(r"\bCI\. ", "Cl. ", t)  # « Cl. » (classe) read with a capital I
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
    if m:
        return m.group(1)
    # OCR: specks read before the letter of the class box (« | ' : D », « 9 D »). Only a lone
    # capital A-G as the last token, with no other such letter, is taken as the class.
    tokens = re.findall(r"[^\W_]+", raw)
    singles = [t for t in tokens if re.fullmatch(r"[A-G]", t)]
    if tokens and singles == [tokens[-1]]:
        return tokens[-1]
    return f"AUTRE: {raw.strip()}"


CHECKBOX = re.compile("[☐☑☒]")
PUNCT_ONLY = re.compile(r"^[\W_]*$")


def normalize_code(raw: str, letters: str) -> str | None:
    """« Go01 », « RO1 », « -G04. », « E 03 » -> « G01 », « R01 », « G04 », « E03 ».
    Codes have two digits: a single one (« RO ») cannot tell R01 from R09 -> None."""
    m = re.match(rf"^[\W_]*([{letters}])\s*([0-9oOIl|S]{{1,3}})[\W_]*$", raw.strip())
    if not m or len(m.group(2)) < 2 or not re.search(r"[0-9oO]", m.group(2)):
        return None
    digits = m.group(2).translate(str.maketrans("oOIl|S", "001115"))
    # Three characters: one glyph read twice. « 0O2 », « o01 » -> 02, 01 whichever is the
    # extra one; « Ol1 » is E01 with the « 1 » doubled or E11 with a stray « O »: unreadable
    # (#123: E01's verdict was attached to an invented E11).
    if len(digits) == 3 and digits[1] == digits[2] != digits[0]:
        return None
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
    "Cl. én",
    "Émis. GES",
    "Cl. GES",
    "Concl.",
    "Cmax",
    "Nb UD",
}


BULLET_START = re.compile(r"^[-–—=_]+\s")  # OCR may read the dash as « = » / « _ »


COMPACT_SEGMENT = re.compile(r"(?:^|\|)\s*[^:|]{1,25}:\s*[^\s|]")
NOISE_TOKEN = re.compile(r"^(?:[^\w]+|[a-zé])$")


def clean_value(value: str) -> str:
    """Value of a « Label   value » line read by OCR: the table borders become « | » and
    specks become stray marks (« ‘ | LYS-22-5660 | », « - A34 », « c ‘Montclair »). Keep the
    last bordered cell that has content, then drop leading / trailing marks."""
    if "|" in value:
        cells = [c.strip() for c in value.split("|")]
        value = next((c for c in reversed(cells) if re.search(r"\w", c)), value)
    tokens = value.split()
    while tokens and NOISE_TOKEN.match(tokens[0]) and tokens[0] != "à":
        tokens.pop(0)
    while tokens and re.fullmatch(r"[^\w]+", tokens[-1]):
        tokens.pop()
    return " ".join(tokens).lstrip("'").strip(" :")


def _is_bullet(line: str) -> bool:
    """« – E03 - Libellé : … »: a dash, then an inner « - » separator. A lone OCR speck read
    as a dash before an ordinary line (« - Cadastre XP 0075 ») is not a bullet."""
    return bool(BULLET_START.match(line) and re.search(r"\S\s+[-–—]\s+\S", line[2:]))


# Next bullet whose dash OCR read as other punctuation (« . — G07 - Étanchéité … »): never
# the continuation of the bullet above (#126: it was glued to it and lost).
CODED_BULLET = re.compile(r"^[\W_]*[A-Z]\s?[0-9oOIlS]{2,3}\s*[-–—]\s")


def _merge_wrapped(lines: list[str]) -> list[str]:
    """Narrative bullets wrap over several lines: glue the continuation back."""
    out: list[str] = []
    for line in lines:
        if (
            out
            and _is_bullet(out[-1])
            and not BULLET_START.match(line)
            and not CODED_BULLET.match(line)
            and not line.startswith(("[page", "Document fictif"))
            and not out[-1].rstrip(" |").endswith(".")
        ) or (
            out and _is_bullet(out[-1]) and (line[:1].islower() or line.startswith("Observation :"))
        ):
            out[-1] = f"{out[-1].rstrip(' |')} {line}"
        else:
            out.append(line)
    return out


class Document:
    """Key/value view of the text, built from three label conventions."""

    def __init__(self, texte: str) -> None:
        # A checkbox line (Word forms: « Radon ☒ Oui ☐ Non ») is never read: which box is
        # ticked is left to the reader of the document (alert raised by the Word reader).
        self.texte = "\n".join(
            ln for ln in clean_ocr(texte).splitlines() if not CHECKBOX.search(ln)
        )
        self.lines = _merge_wrapped([ln.strip() for ln in self.texte.splitlines() if ln.strip()])
        self.flat = re.sub(r"\s+", " ", self.texte)
        self.kv: dict[str, str] = {}
        self.source_line: dict[str, str] = {}
        labels = sorted(
            ((lab, f) for f, labs in LABELS.items() for lab in labs), key=lambda x: -len(x[0])
        )
        for line in self.lines:
            if len(COMPACT_SEGMENT.findall(line)) >= 2:  # compact « Abbr.: value | Abbr.: value »
                for seg in line.split("|"):
                    self._match(seg.strip(), labels, line, require_colon=True)
                continue
            # OCR specks / table borders before the label: « . Classe énergie | F »
            leader = re.sub(r"\s*\.{3,}\s*", " :: ", re.sub(r"^[^\w(]+\s*", "", line))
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
            if not require_colon:
                value = clean_value(value)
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


#: Prefix of the alert raised when a verdict read by OCR is left empty (goes to review).
UNREADABLE_VERDICT = "verdict illisible : "
#: Verdict fields of ``resultat``: scalars, then lists as (list, item key, verdict key).
VERDICT_SCALARS = (
    "classe_energie",
    "classe_ges",
    "presence_amiante",
    "presence_plomb",
    "presence_termites",
)
VERDICT_LISTS = (
    ("points_controle", "code", "resultat"),
    ("materiaux", "materiau", "resultat"),
    ("risques", "code", "exposition"),
)


def clear_unreadable_verdicts(resultat: dict[str, Any]) -> list[str]:
    """Empty every « AUTRE: … » verdict and return one alert per emptied field.

    On a scan, a verdict outside the controlled vocabulary is a reading error far more often
    than an unusual written value: keeping it would put a wrong decision in the base."""
    alertes: list[str] = []

    def unreadable(value: Any) -> bool:
        return isinstance(value, str) and value.startswith("AUTRE")

    for name in VERDICT_SCALARS:
        if unreadable(resultat.get(name)):
            lu = resultat[name][6:].strip()
            resultat[name] = None
            alertes.append(f"{UNREADABLE_VERDICT}resultat.{name} (lu « {lu} »)")
    for name, key, verdict in VERDICT_LISTS:
        for item in resultat.get(name) or []:
            if unreadable(item.get(verdict)):
                lu = item[verdict][6:].strip()
                item[verdict] = None
                alertes.append(
                    f"{UNREADABLE_VERDICT}resultat.{name}[{item.get(key)}].{verdict} (lu « {lu} »)"
                )
    return alertes


# Lists whose item key is unique in a report (a code): two items with the same key are two
# readings of one row. Materials are not: one material may sit in several places.
UNIQUE_KEY_LISTS = (("points_controle", "code", "resultat"), ("risques", "code", "exposition"))


def clear_contradictions(resultat: dict[str, Any]) -> list[str]:
    """One item per code, verdict emptied with an alert when OCR read the same code twice
    with different verdicts (« R06 … NON EXPOSÉ » and « R06 … EXPOSÉ », issue #123): which
    one is on the page cannot be told, so neither is kept."""
    alertes: list[str] = []
    for name, key, verdict in UNIQUE_KEY_LISTS:
        items = resultat.get(name)
        if not isinstance(items, list):
            continue
        kept: list[Any] = []
        first: dict[str, dict[str, Any]] = {}
        seen: dict[str, set[str]] = {}
        for item in items:
            cle = item.get(key) if isinstance(item, dict) else None
            if not cle or cle == UNREADABLE_KEY:
                kept.append(item)
                continue
            if cle not in first:
                first[cle] = item
                kept.append(item)
            elif not first[cle].get("libelle") and item.get("libelle"):
                first[cle]["libelle"] = item["libelle"]
            if item.get(verdict) is not None:
                seen.setdefault(cle, set()).add(str(item[verdict]))
        for cle, verdicts in seen.items():
            if len(verdicts) > 1:
                first[cle][verdict] = None
                lu = " / ".join(sorted(verdicts))
                alertes.append(
                    f"{UNREADABLE_VERDICT}resultat.{name}[{cle}].{verdict} (lu « {lu} »)"
                )
        resultat[name] = kept
    return alertes


#: Scalar verdicts announced by the document (OCR-tolerant pattern on the folded text, line
#: breaks joined): when one is seen but its value was not read, the verdict goes to review.
SCALAR_ANNOUNCED = {
    "classe_energie": re.compile(r"(?:classe|etiq\w*|\b[ce][l1i]\.?)\W*(?:energ|en\b)"),
    "classe_ges": re.compile(r"(?:classe|\b[ce][l1i]\.?)\W*ges\b|etiq\w*\W*climat"),
    "presence_amiante": re.compile(r"conclu|resultat du reperage"),
    "presence_plomb": re.compile(r"\bseuil\b|au\W?dela"),
    "presence_termites": re.compile(r"conclu|resultat du constat"),
    "zone_sismicite": re.compile(r"\bsism"),
    "potentiel_radon": re.compile(r"\br[ae]don\b"),
}


def unread_scalars(doc: Document, resultat: dict[str, Any], alertes: list[str]) -> list[str]:
    """Scans only (#128): one « verdict illisible » alert per scalar verdict of ``resultat``
    left empty although the document announces it (its label is seen, « Étiquette énergie . @ »,
    « Sism: 1 Redon: 1 »). Nothing is guessed: the value stays empty, a reviewer reads it."""
    flat = fold(doc.flat)
    found: list[str] = []
    for name, announced in SCALAR_ANNOUNCED.items():
        if name not in resultat or resultat[name] is not None:
            continue
        if any(a.startswith(f"{UNREADABLE_VERDICT}resultat.{name}") for a in alertes):
            continue
        # The line that announces it, else (label cut by a line break) the folded text.
        line = next((ln for ln in doc.lines if announced.search(fold(ln))), None)
        m = announced.search(flat) if line is None else None
        if line is None and m is None:
            continue
        lu = (line if line is not None else flat[m.start() : m.start() + 60] if m else "").strip(
            " .:;|[]"
        )
        found.append(f"{UNREADABLE_VERDICT}resultat.{name} (lu « {lu} »)")
    return found


def extract(texte: str, code: TypeDiagnostic, ocr: bool = False) -> dict[str, Any]:
    """Heuristic extraction; with ``ocr``, unreadable verdicts are left empty with an alert."""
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
        payload["resultat"], extrait = _amiante(doc, alertes, ocr)
    elif code is TypeDiagnostic.PLOMB:
        payload["resultat"], extrait = _plomb(doc, ocr)
    elif code in (TypeDiagnostic.ELECTRICITE, TypeDiagnostic.GAZ):
        payload["resultat"], extrait = _points(
            doc, "E" if code is TypeDiagnostic.ELECTRICITE else "G", alertes, ocr
        )
    elif code is TypeDiagnostic.TERMITES:
        payload["resultat"], extrait = _termites(doc, ocr)
    elif code is TypeDiagnostic.ERP:
        payload["resultat"], extrait = _erp(doc, alertes, ocr)
    elif code is TypeDiagnostic.CARREZ:
        payload["resultat"], extrait = _carrez(doc)

    if ocr and isinstance(payload.get("resultat"), dict):
        alertes += clear_unreadable_verdicts(payload["resultat"])
        alertes += clear_contradictions(payload["resultat"])
        alertes += unread_scalars(doc, payload["resultat"], alertes)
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
        m = doc.search(r"s'élève à (.+?)(?:, ce qui correspond|\.(?= |$))")
        conso = m.group(1) if m else None
    if ce is None:
        m = doc.search(r"classe énergie ([A-G])\b")
        ce = m.group(1) if m else None
    if em is None:
        m = doc.search(r"estimées à (.+?)(?:, soit|\.(?= |$))")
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


# Compact grid header whose borders were lost by OCR: « Mat. . : Loc... Rés. »
AMIANTE_OCR_HEADER = re.compile(r"^mat\W.*\bloc\W.*\bres\b")
GLUED_PRESENCE = re.compile(r"^(.+?)[\s.:;|']+(présence|absence|prés\.|abs\.)$", re.IGNORECASE)


def _amiante_row(cells: list[str]) -> dict[str, Any] | None:
    """Material | location | result, tolerant to OCR: border cells read as empty / noise,
    result glued to the location (« Cuisine Prés. »). Not a row without a result cell."""
    parts = [c for c in cells if not PUNCT_ONLY.match(c)]
    if not parts:
        return None
    key = fold(parts[-1]).strip(" :;'")
    resultat = PRESENCE.get(key) or PRESENCE.get(key.rstrip(" ."))  # « Absence . » (speck)
    if resultat is not None and len(parts) >= 2:
        body = parts[:-1]
    elif m := GLUED_PRESENCE.match(parts[-1]):
        body, resultat = [*parts[:-1], m.group(1)], PRESENCE[fold(m.group(2))]
    elif len(parts) >= 3:  # three columns, unknown result word: kept as written
        body, resultat = parts[:-1], f"AUTRE: {parts[-1]}"
    else:
        return None
    return {
        "materiau": strip_leader_noise(body[0]),
        "localisation": " ".join(c.strip(" .:;") for c in body[1:]) or None,
        "resultat": resultat,
    }


AMIANTE_VERDICT_WORD = re.compile(r"\b(?:pr[ée]sence|absence|pr[ée]s\.|abs\.)[\s.|]*$", re.I)


def _bordered_row(cells: list[str]) -> bool:
    parts = [c for c in cells if not PUNCT_ONLY.match(c)]
    return len(parts) >= 2 and _is_row_like(" ".join(parts))


def _amiante_line(line: str) -> dict[str, Any] | None:
    """One material read from a line outside a bordered grid (leader, compact, bullet)."""
    # « Enduit (Cuisine) ...... ABSENCE »; OCR turns the leader into « . » / « : » noise.
    m = re.match(r"^(.+?) \(([^)]+)\)[\s.:;|']*(PRÉSENCE|ABSENCE|PRESENCE)[\s.|]*$", line)
    if m:
        return {
            "materiau": m.group(1).strip(),
            "localisation": m.group(2),
            "resultat": PRESENCE[fold(m.group(3))],
        }
    m = re.match(r"^(?![–-] )([A-ZÉ][^|:]+?)[\s|.]+(Prés\.|Abs\.|Présence|Absence)$", line)
    if m and not fold(line).startswith(("concl", "conclusion", "mat")):
        return {
            "materiau": m.group(1).strip(" .|"),
            "localisation": None,
            "resultat": PRESENCE[fold(m.group(2))],
        }
    # « — Dalles - Cuisine : absence d'amiante. »; OCR may read the dash as « = ».
    m = re.match(r"^[-–—_=]+\s*(.+?)\s+[-–—]\s+(.+?)\s*:\s*(présence|absence) d'amiante", line)
    if m:
        return {
            "materiau": m.group(1).strip(),
            "localisation": m.group(2).strip(),
            "resultat": PRESENCE[fold(m.group(3))],
        }
    return None


# Material bullet of a scan whose dash or separator OCR lost (« ee Mastic de vitrage - Toiture:
# absence d amiante. »): its verdict word is seen, the row cannot be read (#128).
OCR_MATERIAL_BULLET = re.compile(
    r"^(?![\W_]*(?:resultat du reperage|concl))"  # the report's conclusion is not a material
    r".*\b(?:presence|absence)\s+d\W*\s*amiante\W*$"
)


def _amiante(
    doc: Document, alertes: list[str] | None = None, ocr: bool = False
) -> tuple[dict[str, Any], str | None]:
    alertes = [] if alertes is None else alertes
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
    used: set[int] = set()  # lines read as the grid header or as a material
    for i, line in enumerate(doc.lines):
        cells = [c.strip() for c in line.split("|")]
        if fold(cells[0]) in ("materiau", "mat.") or AMIANTE_OCR_HEADER.match(fold(line)):
            in_grid = True
            used.add(i)
            continue
        row = _amiante_row(cells) if in_grid else None
        if row is None:
            row = _amiante_line(line)
            # A bordered row whose result cannot be read does not end the grid.
            in_grid = in_grid and _bordered_row(cells)
        if row is not None:
            materiaux.append(row)
            used.add(i)
    known = {str(m["materiau"]) for m in materiaux}
    reported: set[str] = set()  # lines already given an alert
    for _, _, line in unread_rows(doc.lines, used, "", set(), AMIANTE_VERDICT_WORD):
        parts = [c.strip() for c in line.split("|") if not PUNCT_ONLY.match(c)]
        materiau = strip_leader_noise(parts[0]) if len(parts) >= 2 else None
        if materiau and materiau not in known:  # same name twice: the key would be ambiguous
            known.add(materiau)
            materiaux.append({"materiau": materiau, "localisation": None, "resultat": None})
            alertes.append(_unread_alert("materiaux", materiau, "resultat", parts[-1]))
        else:
            alertes.append(_unread_alert("materiaux", UNREADABLE_KEY, "resultat", line))
        reported.add(line)
    if ocr:
        for i, line in enumerate(doc.lines):
            if i not in used and line not in reported and OCR_MATERIAL_BULLET.search(fold(line)):
                alertes.append(_unread_alert("materiaux", UNREADABLE_KEY, "resultat", line))
    return {"presence_amiante": presence, "materiaux": materiaux}, extrait


# Scan of the lead threshold row with a damaged label (« Plomb au-delà du seuil de 1 mg/em? »,
# « Dépassement du seuil (1 ma/cm?) NON »): the answer is the last word of the row (#128).
OCR_SEUIL_ROW = re.compile(r"^[\W_]*(?:plomb au\W?dela du seuil|depassement du seuil)\b")
OUI_NON = re.compile(r"\b(oui|non)\b")


def _ocr_seuil(doc: Document) -> str | None:
    """« oui » / « non » ending the lead threshold row of a scan, when it is the only one."""
    for line in doc.lines:
        f = fold(line)
        if OCR_SEUIL_ROW.match(f):
            answers = OUI_NON.findall(f)
            last = re.findall(r"[^\W_]+", f)
            if len(answers) == 1 and last and last[-1] == answers[0]:
                return answers[0]
    return None


def _plomb(doc: Document, ocr: bool = False) -> tuple[dict[str, Any], str | None]:
    cmax = doc.get("cmax")
    nb = doc.get("nb_ud")
    seuil = doc.get("seuil_plomb")
    if ocr and {"oui": "PRESENCE", "non": "ABSENCE"}.get(fold(seuil or "")) is None:
        seuil = _ocr_seuil(doc) or seuil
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


OCR_CODE = r"[\W_]*[{p}]?\s?[0-9oOIlS]{{1,3}}"
# Narrative bullet read by OCR: « — EO1 - Libellé : non vérifiable (localisation : Cave).
# Observation : Appareil hors service. | » (dash, code digits and borders are noisy).
OCR_BULLET = (
    r"^[-–—=_\s]*(?P<code>{code})\s*[-–—]\s*(?P<lib>.+?)\s*:\s*"
    r"(?P<res>conforme|anomalie constat[ée]e|non v[ée]rifiable)"
    r"(?:\s*\(\s*localisation\s*:\s*(?P<loc>[^)]+?)\s*\))?\s*[.,]?"
    r"(?:\s*Observation\s*:?\s*(?P<obs>.+?))?[\s.|:]*$"  # « conforme... : » (#126)
)
# Location / observation printed on the line under the point (dotted-leader forms).
CONTINUATION = re.compile(
    r"^[\W_]*(?:Localisation\s*:\s*(?P<loc>.+?))?\s*(?:[-–—]\s*)?"
    r"(?:Observation\s*:?\s*(?P<obs>.+?))?[\s.:;|]*$"
)
# A result word printed at the end of a cell (grid whose « Résultat » column was lost by OCR).
TRAILING_RESULT = re.compile(r"^(.+?)[\s.:|\[\]-]+((?i:conforme|anomalie|non v[ée]rifiable)|NV)$")


def _code(raw: str, prefix: str) -> str | None:
    """Normalized code; OCR sometimes drops the type letter of a bullet (« — 10 - … »)."""
    code = normalize_code(raw, prefix)
    if code is None and re.fullmatch(r"[\W_]*\d{2}", raw.strip()):
        code = normalize_code(f"{prefix}{raw.strip(' -–—.')}", prefix)
    return code


def strip_leader_noise(label: str) -> str | None:
    """OCR reads the dotted leader between a label and its result as a stray short token
    (« d'eau Le », « combustion c », « argiles .e »): drop trailing punctuation and
    1-2 letter lowercase fragments or a lone capital, never a real word."""
    tokens = label.split()
    while tokens and (
        PUNCT_ONLY.match(tokens[-1])
        or re.fullmatch(r"[\W_]*(?:[A-Za-zé]?[a-zé]|[A-Z])[\W_]*", tokens[-1])
    ):
        tokens.pop()
    return " ".join(tokens).strip(" .:|") or None


def _continuation(line: str) -> tuple[str | None, str | None] | None:
    if not re.match(r"^[\W_]*(Localisation\s*:|Observation\b)", line):
        return None
    m = CONTINUATION.match(line)
    if not m:
        return None
    loc, obs = (g.strip(" .:;|") if g else None for g in (m.group("loc"), m.group("obs")))
    return loc or None, obs or None


def _points(
    doc: Document, prefix: str, alertes: list[str] | None = None, ocr: bool = False
) -> tuple[dict[str, Any], str | None]:
    """Control points (electricity, gas). A row that is seen but cannot be read (code or result
    unreadable) is never guessed: it raises an unreadable-verdict alert (Alexandre, 6 Dec)."""
    alertes = [] if alertes is None else alertes
    points: list[dict[str, Any]] = []
    code_re = rf"{prefix}\s?\d{{2}}"
    lines = doc.lines
    roles: list[str] | None = None
    used: set[int] = set()  # lines read as a header, a point or a point's continuation
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        header = grid_header(line) if "|" in line else None
        if header is not None or PLAIN_POINTS_HEADER.match(fold(line)):
            roles = header if header is not None else roles
            used.add(i)
            continue
        if i in used:  # continuation line of the previous point
            continue
        point = _point_from_line(line, nxt, roles, prefix)
        if point is not None:
            points.append(point)
            used.add(i)
            if _continuation(nxt) is not None:
                used.add(i + 1)
    known = {p["code"] for p in points}
    for point, alerte in unread_points(lines, used, roles, prefix, known, ocr):
        if point is not None:
            points.append(point)
        alertes.append(alerte)
    extrait = next(
        (
            ln
            for ln in lines
            if re.search(r"anomalie|\| A\b", ln, re.IGNORECASE) and re.search(code_re, ln)
        ),
        next((ln for ln in lines if re.match(code_re, ln)), None),
    )
    return {"points_controle": points}, extrait


def _point_from_line(
    line: str, nxt: str, roles: list[str] | None, prefix: str
) -> dict[str, Any] | None:
    """One control point read from one line (grid row, narrative bullet, dotted-leader form,
    OCR fallback), or None."""
    code_re = rf"{prefix}\s?\d{{2}}"
    ocr_code = OCR_CODE.format(p=prefix)
    row = split_row(line, prefix) if "|" in line else None
    if row is not None:  # grid row (text layer or OCR)
        point = _grid_point(row, roles)
        if point is not None:
            return _with_continuation(point, nxt)
    m = re.match(
        rf"^[–-] ({code_re}) - (.+?) : (conforme|anomalie constatée|non vérifiable)"
        r"(?: \(localisation : ([^)]+)\))?\.(?: Observation : (.+?)\.)?$",
        line,
    )
    if m:
        return {
            "code": m.group(1),
            "libelle": m.group(2),
            "resultat": _resultat_point(m.group(3)),
            "localisation": m.group(4),
            "commentaire": m.group(5),
        }
    m = re.match(
        rf"^({code_re})\s+(.+?)\s*(?:\.{{3,}}|::)\s*(CONFORME|ANOMALIE|NON VÉRIFIABLE)$", line
    )
    if m:
        return _with_continuation(
            {
                "code": m.group(1),
                "libelle": m.group(2).strip(),
                "resultat": _resultat_point(m.group(3)),
                "localisation": None,
                "commentaire": None,
            },
            nxt,
        )
    # OCR: narrative bullet with a noisy dash / code
    m = re.match(OCR_BULLET.format(code=ocr_code), line, re.IGNORECASE)
    code = _code(m.group("code"), prefix) if m else None
    if m and code:
        return {
            "code": code,
            "libelle": strip_leader_noise(m.group("lib")),
            "resultat": _resultat_point(m.group("res")),
            "localisation": m.group("loc"),
            "commentaire": (m.group("obs") or "").strip(" .|") or None,
        }
    # OCR fallback: « E03 Libellé … NV Salle de bains Partie non accessible »
    m = re.match(rf"^({ocr_code})[\s|.]+(.+?)[\s|.:]+{RESULT_WORDS}(?:[\s|]+(.*))?$", line)
    code = normalize_code(m.group(1), prefix) if m else None
    if m and code:
        reste = [c.strip(" .:;|") for c in (m.group(4) or "").split("|")]
        reste = [c for c in reste if c and not PUNCT_ONLY.match(c)]
        return _with_continuation(
            {
                "code": code,
                "libelle": strip_leader_noise(m.group(2)),
                "resultat": _resultat_point(m.group(3)),
                "localisation": reste[0] if reste else None,
                "commentaire": " ".join(reste[1:]) or None,
            },
            nxt,
        )
    return None


# Header of a control-point grid whose borders were lost by OCR (« Code Libellé Rés. … »).
PLAIN_POINTS_HEADER = re.compile(r"^code\W+(?:libelle|point de controle)\b")
# Item key used in the alert when the code of a row cannot be read: the row cannot be
# attached to any point, so the verdict stays blocking until a reviewer decides.
UNREADABLE_KEY = "illisible"
# Lines that are never a row: page markers, footers, legends.
NOT_A_ROW = re.compile(r"^(?:\[page|document fictif|c = conforme|legende)")


def _is_row_like(line: str) -> bool:
    """Enough real words to be a table row, not a speck line (« CT eee ee », « | . | »)."""
    return len(re.findall(r"[^\W\d_]{3,}", line)) >= 2 and not NOT_A_ROW.match(fold(line))


def _unread_alert(liste: str, cle: str, verdict: str, lu: str | None) -> str:
    lu = (lu or "").strip(" .:;|[]")
    suffix = f" (lu « {lu} »)" if lu else ""
    return f"{UNREADABLE_VERDICT}resultat.{liste}[{cle}].{verdict}{suffix}"


# Start of a table whose header OCR did not recognise as one (« Libellé », « Code ‘ Risque »,
# the legend « C = conforme … »): the rows below it, up to the first row read, belong to the
# table (#126).
LOOSE_TABLE_START = re.compile(
    r"^[\W_]*(?:code\W+(?:libelle|risque)|libelle|risque\W+expo|c\s*=\s*conforme)\b"
    r"|^[\W_]*code[\W_]*$"
)


def _is_coded_row(rest: str, verdict_word: re.Pattern[str] | None) -> bool:
    """After a readable code, at least one word of a label or a verdict word (« R04 roux de »)."""
    if re.search(r"[^\W\d_]{3,}", rest):
        return True
    return verdict_word is not None and verdict_word.search(rest) is not None


def unread_rows(
    lines: list[str],
    used: set[int],
    prefix: str,
    known: set[str],
    verdict_word: re.Pattern[str] | None = None,
    ocr: bool = False,
) -> list[tuple[str | None, str, str]]:
    """Rows of a table that were seen but not read, as (code or None, rest of the row, line).

    - a row whose code is readable (« G05 | Ventilation … | Ce ») and not read elsewhere;
    - a row without a readable code that sits between two rows that were read, or right
      before the first / after the last one when it ends with a verdict word
      (« Tuyauteries fixes d'alimentation CONFORME »).
    ``used``: lines read as a header, a row or a row's continuation; ``prefix``: letter of
    the codes (empty for a table without codes).

    With ``ocr`` (scans, #126: a row announced by the document must never be lost without an
    alert): a code may follow any punctuation (« | RO2 | », « . RO6 »), sit above the first
    row read and carry a single word; rows without a code ending with a verdict word are
    looked for in the whole run of such lines above and below the rows read; rows between a
    table start missed by the header rules (:data:`LOOSE_TABLE_START`) and the first row read
    are rows of the table."""
    if not used and ocr:
        # Nothing read: the table starts at its header, if OCR read one.
        head = next((i for i, ln in enumerate(lines) if LOOSE_TABLE_START.match(fold(ln))), None)
        used = set() if head is None else {head}
    if not used:
        return []
    first, last = min(used), max(used)
    # On a scan, a code may follow punctuation or a first cell of specks (« cs u : D | RO3 »).
    lead = r"(?:[^|]*\|)?[\W_]*" if ocr else r"[-–—=_\s]*"
    code_start = re.compile(
        rf"^{lead}(?P<code>[{prefix}]\s?[0-9oOIlS]{{2,3}})(?![\w'])"
        r"[\s|.:;\-–—]*(?P<rest>.*)$"
        if prefix
        else r"(?!)"  # rows without a code (asbestos materials)
    )
    # Row right before the first one read, or above its « Localisation : … » line (the
    # continuation of an unread first row, #123).
    top = first - 1
    if top >= 1 and _continuation(lines[top]) is not None:
        top -= 1

    # On a scan, a code too damaged to be read (« — RO - Inondation : bien non 16m »).
    damaged_code = re.compile(rf"^[\W_]*[{prefix}]\s?[0-9oOIlS]{{1,3}}(?![\w'])")

    def edge_row(i: int) -> bool:
        line = lines[i]
        announced = verdict_word is not None and verdict_word.search(line) is not None
        if ocr and prefix and damaged_code.match(line):
            announced = True
        return i not in used and _is_row_like(line) and _continuation(line) is None and announced

    def coded_row(i: int) -> bool:
        m = code_start.match(lines[i])
        return (
            m is not None
            and normalize_code(m.group("code"), prefix) is not None
            and _is_coded_row(m.group("rest"), verdict_word)
        )

    edges = {top, first - 1, last + 1}
    start = first
    if ocr:
        # Whole runs of table rows (read, coded or ending with a verdict word) above and
        # below the rows read: rows of the run ending with a verdict word are unread rows.
        def in_run(i: int) -> bool:
            return i in used or coded_row(i) or edge_row(i)

        i = top
        while i >= 0 and in_run(i):
            edges.add(i)
            i -= 1
        i = last + 1
        while i < len(lines) and in_run(i):
            edges.add(i)
            i += 1
        start = next(
            (i for i in range(first - 1, -1, -1) if LOOSE_TABLE_START.match(fold(lines[i]))),
            first,
        )
    found: list[tuple[str | None, str, str]] = []
    for i, line in enumerate(lines):
        if i in used or _continuation(line) is not None:
            continue
        m = code_start.match(line)
        code = normalize_code(m.group("code"), prefix) if m else None
        if m and code:
            if ocr:
                coded = _is_coded_row(m.group("rest"), verdict_word)
            else:
                coded = _is_row_like(line) and i >= first
            if coded and code not in known:
                known.add(code)
                found.append((code, m.group("rest"), line))
            if coded or not ocr:
                continue
        if not _is_row_like(line):
            continue
        if first < i < last or start < i < first or (i in edges and edge_row(i)):
            found.append((None, line, line))
    return found


def unread_points(
    lines: list[str],
    used: set[int],
    roles: list[str] | None,
    prefix: str,
    known: set[str],
    ocr: bool = False,
) -> list[tuple[dict[str, Any] | None, str]]:
    """Control points seen but not read: a point with an empty result when its code is
    readable (plus the alert), the alert alone otherwise. Nothing is guessed."""
    found: list[tuple[dict[str, Any] | None, str]] = []
    word = OCR_POINT_VERDICT_WORD if ocr else POINT_VERDICT_WORD
    for code, rest, line in unread_rows(lines, used, prefix, known, word, ocr):
        if code is None:
            found.append((None, _unread_alert("points_controle", UNREADABLE_KEY, "resultat", line)))
            continue
        libelle, lu = _split_unread_row(rest, roles)
        point = {
            "code": code,
            "libelle": libelle,
            "resultat": None,
            "localisation": None,
            "commentaire": None,
        }
        found.append((point, _unread_alert("points_controle", code, "resultat", lu)))
    return found


POINT_VERDICT_WORD = re.compile(r"\b(?:CONFORME|ANOMALIE|NON V[ÉE]RIFIABLE)[\s.|]*$")
# On a scan, the short result of a grid row (« … d'alimentation C », « … | NV ») too.
OCR_POINT_VERDICT_WORD = re.compile(
    r"(?:\b(?:CONFORME|ANOMALIE|NON V[ÉE]RIFIABLE)|[\s|](?:C|A|NV))[\s.|]*$"
)


def _split_unread_row(
    rest: str, roles: list[str] | None, last_cell: bool = False
) -> tuple[str | None, str | None]:
    """(label, what was read in place of the verdict) of a row whose verdict is unreadable.
    The verdict is in the header's result column, else the last cell (``last_cell``) or the
    second one."""
    if "|" in rest:
        cells = [c.strip() for c in rest.split("|")]
        cells = [c for c in cells if c and not PUNCT_ONLY.match(c)]
        if not cells:
            return None, None
        if roles is not None and "resultat" in roles[1:]:
            pos = roles[1:].index("resultat")
            raw = [c.strip() for c in rest.split("|")]
            lu = raw[pos] if pos < len(raw) else None
            return strip_leader_noise(cells[0]), lu
        if len(cells) < 2:
            return strip_leader_noise(cells[0]), None
        return strip_leader_noise(cells[0]), cells[-1] if last_cell else cells[1]
    rest = rest.strip(" -–—")
    if " : " in rest:
        libelle, lu = rest.split(" : ", 1)
        return strip_leader_noise(libelle), lu
    return strip_leader_noise(rest), None


def _with_continuation(point: dict[str, Any], nxt: str) -> dict[str, Any]:
    """Fill location / observation from a « Localisation : … - Observation : … » line."""
    if point["localisation"] is None and point["commentaire"] is None:
        cont = _continuation(nxt)
        if cont is not None:
            point["localisation"], point["commentaire"] = cont
    return point


def _termites(doc: Document, ocr: bool = False) -> tuple[dict[str, Any], str | None]:
    concl = doc.get("conclusion_termites") or doc.get("conclusion_amiante")
    if concl and ocr:  # speck before the answer on a scan: « _ABSENCE DE TERMITES » (#128)
        concl = re.sub(r"^[\W_]+", "", concl)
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


# « NON EXPOSÉ » with OCR punctuation stuck to the words (« “NON EXPOSÉ », « NON -EXPOSÉ »):
# without it, « EXPOSÉ » alone matched and the risk was read as present (#123).
NEGATED_EXPO = re.compile(
    r"(?:^|\s)[^\w\s]*non[^\w\s]*\s+[^\w\s]*expos[ée][^\w\s]*\s*$", re.IGNORECASE
)
EXPO_RE = re.compile(r"(?:\.{3,}|::|\s|^)(non exposé|exposé|oui|non)\s*$", re.IGNORECASE)


ERP_OCR_BULLET = re.compile(
    r"^[-–—=_\s]*(?P<code>R\s?[0-9oOIlS]{1,3})\s*[-–—]\s*(?P<lib>.+?)\s*:\s*"
    r"bien\s+(?P<expo>non\s+expos[ée]|expos[ée])[\s.|]*$",
    re.IGNORECASE,
)


def _erp_row(row: tuple[str, list[str]]) -> dict[str, Any] | None:
    code, cells = row
    text = " | ".join(c for c in cells if not PUNCT_ONLY.match(c))
    flat = re.sub(r"\s*\|\s*", " ", text).strip()
    negated = NEGATED_EXPO.search(flat)
    if negated:  # « “NON EXPOSÉ », « NON -EXPOSÉ »: the negation is read, never dropped
        libelle = strip_leader_noise(flat[: negated.start()])
        return {"code": code, "libelle": libelle, "exposition": "ABSENCE"}
    m = EXPO_RE.search(flat)
    if not m:
        return None
    libelle = strip_leader_noise(flat[: m.start()])
    return {"code": code, "libelle": libelle, "exposition": EXPO[fold(m.group(1))]}


ERP_HEADER = re.compile(r"^code\W+risque\b")
ERP_VERDICT_WORD = re.compile(r"\b(?:non\s+)?\w?xpos\w*[\s.|]*$", re.IGNORECASE)
# On a scan, the short form of a grid row (« Cavités souterraines Non | ») too (#126).
OCR_ERP_VERDICT_WORD = re.compile(r"\b(?:(?:non\s+)?\w?xpos\w*|oui|non)[\s.|]*$", re.IGNORECASE)


def _erp_line(line: str, alertes: list[str]) -> dict[str, Any] | None:
    """One risk read from one line (OCR bullet, grid row, narrative, dotted-leader form)."""
    m = ERP_OCR_BULLET.match(line) if BULLET_START.match(line) else None
    if m:  # « — ROI - Inondation : bien non exposé. » (OCR)
        code = normalize_code(m.group("code"), "R")
        if code is None:  # « RO » : risk and exposure are readable, the code is not
            lu = m.group("code").strip()
            alertes.append(f"code de risque illisible : « {lu} »")
            # The risk cannot be attached to its code: a human must read it (Alexandre, 6 Dec).
            alertes.append(_unread_alert("risques", UNREADABLE_KEY, "exposition", lu))
        return {
            "code": code,
            "libelle": strip_leader_noise(m.group("lib")),
            "exposition": EXPO[fold(re.sub(r"\s+", " ", m.group("expo")))],
        }
    row = None if BULLET_START.match(line) else split_row(line, "R")
    if row is not None:
        risque = _erp_row(row)
        if risque is not None:
            return risque
    m = re.match(r"^[–-] (R\d{2}) - (.+?) : (bien exposé|bien non exposé)\.?$", line)
    if m:
        return {"code": m.group(1), "libelle": m.group(2), "exposition": EXPO[fold(m.group(3))]}
    m = re.match(
        r"^(R\s?\d{2})[\s|.]+(.+?)[\s|.]*(?:\.{3,}|::)?\s*"
        r"(NON EXPOSÉ|EXPOSÉ|Non exposé|Exposé|Oui|Non)$",
        line,
    )
    if m:
        return {
            "code": m.group(1).replace(" ", ""),
            "libelle": m.group(2).strip(" .|"),
            "exposition": EXPO[fold(m.group(3))],
        }
    return None


def _level(doc: Document, field: str, ocr: bool, alertes: list[str]) -> tuple[int | None, bool]:
    """Seismic zone or radon level (one digit), and whether it was read but left empty. On a
    scan, a value holding several different digits (« 2 ‘ 3 »: two rows read as one) is
    unreadable: emptied with an alert (#123)."""
    raw = doc.get(field)
    if ocr and raw is not None and len(set(re.findall(r"\d", raw))) > 1:
        name = "zone_sismicite" if field == "zone_sismicite" else "potentiel_radon"
        alertes.append(f"{UNREADABLE_VERDICT}resultat.{name} (lu « {raw.strip()} »)")
        return None, True
    return _int_or_none(raw), False


REREAD = re.compile(r"^[\W_]*(?P<code>R\s?[0-9oOIlS]{2,3})(?![\w'])")


def _rereads(lines: list[str], used: set[int], known: set[str]) -> list[dict[str, Any]]:
    """Risks of a scan read a second time on a line of their own (« _ RO6 Pollution des
    sols EXPOSÉ » after « RO6 Pollution des sols NON EXPOSÉ »: rows shifted on a rotated
    page, #123). Returned so that :func:`clear_contradictions` compares the two verdicts;
    lines without a readable exposure are left to :func:`unread_rows`."""
    found: list[dict[str, Any]] = []
    for i, line in enumerate(lines):
        m = REREAD.match(line)
        code = normalize_code(m.group("code"), "R") if m and i not in used else None
        if code is None or code not in known:
            continue
        rest = line[m.end() :] if m else ""
        flat = re.sub(r"\s*\|\s*", " ", rest).strip()
        if NEGATED_EXPO.search(flat):
            exposition = "ABSENCE"
        else:
            e = EXPO_RE.search(flat)
            if not e:
                continue
            exposition = EXPO[fold(e.group(1))]
        found.append({"code": code, "libelle": None, "exposition": exposition})
        used.add(i)
    return found


def _erp(
    doc: Document, alertes: list[str] | None = None, ocr: bool = False
) -> tuple[dict[str, Any], str | None]:
    alertes = [] if alertes is None else alertes
    zone, zone_unread = _level(doc, "zone_sismicite", ocr, alertes)
    radon, radon_unread = _level(doc, "radon", ocr, alertes)
    if zone is None and not zone_unread:
        m = doc.search(r"zone de sismicité (\d)")
        zone = int(m.group(1)) if m else None
    if radon is None and not radon_unread:
        m = doc.search(r"potentiel radon de niveau (\d)")
        radon = int(m.group(1)) if m else None
    risques: list[dict[str, Any]] = []
    used: set[int] = set()  # lines read as the grid header or as a risk
    for i, line in enumerate(doc.lines):
        risque = _erp_line(line, alertes)
        if risque is not None:
            risques.append(risque)
            used.add(i)
        elif ERP_HEADER.match(fold(line)):
            used.add(i)
    known = {r["code"] for r in risques if r["code"]}
    if ocr:
        risques += _rereads(doc.lines, used, known)
    word = OCR_ERP_VERDICT_WORD if ocr else ERP_VERDICT_WORD
    for code, rest, line in unread_rows(doc.lines, used, "R", known, word, ocr):
        if code is None:
            alertes.append(_unread_alert("risques", UNREADABLE_KEY, "exposition", line))
            continue
        libelle, lu = _split_unread_row(rest, None, last_cell=True)
        risques.append({"code": code, "libelle": libelle, "exposition": None})
        alertes.append(_unread_alert("risques", code, "exposition", lu))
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


# Grid header cell -> field (accents folded). Lets a row be read by column name, so that a
# location and an observation stay apart even when one of them, or the result, is empty.
HEADER_ROLES = {
    "code": "code",
    "point de controle": "libelle",
    "libelle": "libelle",
    "resultat": "resultat",
    "res.": "resultat",
    "localisation": "localisation",
    "loc.": "localisation",
    "observation": "commentaire",
    "obs.": "commentaire",
}


def grid_header(line: str) -> list[str] | None:
    """Roles of the columns of a control-point grid header, or None for any other line."""
    roles = [HEADER_ROLES.get(fold(c)) for c in line.split("|")]
    if len(roles) >= 3 and roles[0] == "code" and None not in roles:
        return [r for r in roles if r is not None]
    return None


def _result_key(cell: str) -> str | None:
    """Controlled result word of a cell, tolerant to border marks (« [NV », « C. »)."""
    key = fold(cell).strip(" .[](){}|-")
    return key if key in RESULTATS else None


def _grid_point(
    row: tuple[str, list[str]], roles: list[str] | None = None
) -> dict[str, Any] | None:
    """Code | libellé | résultat | localisation | observation. With the header's column roles,
    cells are read by column; otherwise (or if the row does not fit the header) by content."""
    code, cells = row
    if roles is not None and len(cells) <= len(roles) - 1:
        point = _grid_point_by_column(code, cells, roles[1:])
        if point is not None:
            return point
    return _grid_point_by_content(code, cells)


def _clean_cell(cell: str | None) -> str | None:
    if cell is None or PUNCT_ONLY.match(cell):
        return None
    return cell.strip(" .:;|[]") or None


def _grid_point_by_column(code: str, cells: list[str], roles: list[str]) -> dict[str, Any] | None:
    by_role = dict(zip(roles, [*cells, *[""] * (len(roles) - len(cells))], strict=True))
    libelle = by_role.get("libelle", "")
    result = _result_key(by_role.get("resultat", ""))
    if result is None:  # result printed / read at the end of the label cell
        m = TRAILING_RESULT.match(libelle)
        if m is None:
            return None
        libelle, result = m.group(1), _result_key(m.group(2))
    return {
        "code": code,
        "libelle": strip_leader_noise(libelle),
        "resultat": RESULTATS.get(result or ""),
        "localisation": _clean_cell(by_role.get("localisation")),
        "commentaire": _clean_cell(by_role.get("commentaire")),
    }


def _grid_point_by_content(code: str, cells: list[str]) -> dict[str, Any] | None:
    """The result is the first cell in the controlled vocabulary; empty / noise cells from
    the table borders are ignored, but the original column index separates location from
    observation when only one of them is filled."""
    idx = next((i for i, c in enumerate(cells) if _result_key(c)), None)
    if idx is None:
        glued = next(((i, m) for i, c in enumerate(cells) if (m := TRAILING_RESULT.match(c))), None)
        if glued is None:
            return None
        i, m = glued
        cells = [*cells[:i], m.group(1), m.group(2), *cells[i + 1 :]]
        idx = i + 1
    libelle = strip_leader_noise(" ".join(c for c in cells[:idx] if not PUNCT_ONLY.match(c)))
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
        "resultat": RESULTATS.get(_result_key(cells[idx]) or ""),
        "localisation": loc,
        "commentaire": obs,
    }
