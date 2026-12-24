"""Password hashing and signed session tokens (stdlib only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

ITERATIONS = 600_000  # OWASP recommendation for PBKDF2-HMAC-SHA256
# Example values published in the repository: never used to sign (anyone could forge a session).
CLES_PUBLIQUES = frozenset({"", "dev-secret-change-me", "demo-secret-a-changer", "change-me"})
FICHIER_CLE = "cle_session"


def cle_session(secret_key: str, data_dir: Path) -> str:
    """The key that signs the sessions: ``secret_key``, or a random one kept in ``data_dir``
    (readable by its owner only) when none was chosen."""
    if secret_key not in CLES_PUBLIQUES:
        return secret_key
    fichier = data_dir / FICHIER_CLE
    if not fichier.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        provisoire = data_dir / f"{FICHIER_CLE}.{secrets.token_hex(8)}"
        descripteur = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descripteur, "w") as f:
            f.write(secrets.token_hex(32))
        try:
            os.link(provisoire, fichier)  # two processes starting together: the first one wins
        except FileExistsError:
            pass
        finally:
            provisoire.unlink()
    return fichier.read_text().strip()


def version_mdp(mot_de_passe_hash: str) -> str:
    """Short print of the stored hash, put in the session: a new password ends the old ones."""
    return hashlib.sha256(mot_de_passe_hash.encode()).hexdigest()[:16]


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(candidate.hex(), digest)


def hash_ancien(stored: str) -> bool:
    """True when ``stored`` was made with fewer iterations than today."""
    parts = stored.split("$")
    return len(parts) == 4 and int(parts[1]) < ITERATIONS


def sign_token(payload: dict[str, object], secret: str, ttl_s: int = 12 * 3600) -> str:
    body = dict(payload, exp=int(time.time()) + ttl_s)
    raw = base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode()).decode()
    sig = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def read_token(token: str, secret: str) -> dict[str, object] | None:
    try:
        raw, sig = token.rsplit(".", 1)
    except ValueError:
        return None
    expected = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        body = json.loads(base64.urlsafe_b64decode(raw.encode()))
    except ValueError:
        return None
    if not isinstance(body, dict) or int(body.get("exp", 0)) < time.time():
        return None
    return body
