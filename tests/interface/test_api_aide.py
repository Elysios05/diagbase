"""Issue #129: the help panel links to the user guide, served by the application."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from diagbase.api import aide


def test_guide_utilisateur_servi_en_texte_sans_connexion(client: TestClient) -> None:
    r = client.get("/api/aide/guide-utilisateur")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert "charset=utf-8" in r.headers["content-type"]
    assert r.text.startswith("# Guide utilisateur")
    guide = Path(__file__).resolve().parents[2] / "docs" / "guide-utilisateur.md"
    assert r.text == guide.read_text(encoding="utf-8")


def test_guide_absent_404_en_francais(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(aide, "GUIDE", tmp_path / "absent.md")
    r = client.get("/api/aide/guide-utilisateur")
    assert r.status_code == 404
    assert r.json()["detail"] == "Guide utilisateur introuvable."


def test_images_du_guide_servies_sans_connexion(client: TestClient) -> None:
    r = client.get("/api/aide/images/react/accueil-bureau.png")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    "chemin",
    [
        "react/absente.png",
        "../guide-utilisateur.md",  # not an image, outside captures/
        "..%2F..%2Fpyproject.toml",
        "react",  # a folder
    ],
)
def test_images_du_guide_rien_d_autre(client: TestClient, chemin: str) -> None:
    r = client.get(f"/api/aide/images/{chemin}")
    assert r.status_code == 404


def test_image_hors_captures_refusee(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "captures").mkdir()
    (tmp_path / "secret.png").write_bytes(b"x")
    monkeypatch.setattr(aide, "CAPTURES", tmp_path / "captures")
    assert client.get("/api/aide/images/%2E%2E/secret.png").status_code == 404
