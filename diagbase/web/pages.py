"""Server-rendered pages (Jinja2 + HTMX). Roles are enforced server-side on every route;
the templates only hide what the current role cannot do."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import ops
from diagbase.auth import COOKIE_NAME, CurrentUser, admin, lecteur, publique, relecteur
from diagbase.config import get_settings
from diagbase.db import get_engine, get_session, session_factory
from diagbase.models import Role, Statut
from diagbase.nlsql.expert import OPERATEURS, Filtre
from diagbase.nlsql.export import CSV_MEDIA_TYPE, XLSX_MEDIA_TYPE, to_csv, to_xlsx
from diagbase.nlsql.service import RejeuError, ask, historique, rejouer, run_expert
from diagbase.nlsql.variantes import FiltreTexte
from diagbase.pipeline.depot import DepotRefuse, archive_committed, deposit
from diagbase.pipeline.workers import effective_settings
from diagbase.review import service as rv
from diagbase.review.garde_alias import verifier_alias_cadastre
from diagbase.security import sign_token, verify_password
from diagbase.views import VIEW_COLUMNS
from diagbase.web.templating import TEMPLATES

router = APIRouter(include_in_schema=False)

ACTION_REQUISE = [Statut.REVIEW_REQUIRED.value, Statut.ERROR.value]


def render(request: Request, name: str, user: CurrentUser, **ctx: Any) -> HTMLResponse:
    ctx.update(
        request=request,
        user=user,
        is_relecteur=user.has(Role.RELECTEUR),
        is_admin=user.has(Role.ADMIN),
        info=request.query_params.get("info"),
        erreur=request.query_params.get("erreur"),
    )
    return TEMPLATES.TemplateResponse(request, name, ctx)


def back(url: str, info: str | None = None, erreur: str | None = None) -> RedirectResponse:
    url, _, fragment = url.partition("#")
    sep = "&" if "?" in url else "?"
    if info:
        url += f"{sep}info={quote(info)}"
    elif erreur:
        url += f"{sep}erreur={quote(erreur)}"
    if fragment:
        url += f"#{fragment}"
    return RedirectResponse(url, status_code=303)


def _settings() -> Any:
    with session_factory()() as s:
        return effective_settings(s, get_settings())


def _engine(session: Session) -> Engine:
    bind = session.get_bind()
    return bind if isinstance(bind, Engine) else get_engine()


# --- Authentication ---------------------------------------------------------------------


@router.get("/connexion", response_class=HTMLResponse)
def page_connexion(request: Request, user: CurrentUser = Depends(publique)) -> HTMLResponse:
    return render(request, "connexion.html", user)


@router.post("/connexion")
def connexion(
    request: Request,
    login: str = Form(...),
    mot_de_passe: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(publique),
) -> Response:
    row = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == login.strip()))
    if row is None or not row.actif or not verify_password(mot_de_passe, row.mot_de_passe_hash):
        return back("/connexion", erreur="Identifiant ou mot de passe incorrect.")
    resp = back("/", info=f"Bienvenue, {row.nom}.")
    resp.set_cookie(
        COOKIE_NAME,
        sign_token({"sub": row.login}, get_settings().secret_key),
        httponly=True,
        samesite="lax",
    )
    return resp


@router.post("/deconnexion")
def deconnexion(user: CurrentUser = Depends(publique)) -> Response:
    resp = back("/connexion", info="Vous êtes déconnecté.")
    resp.delete_cookie(COOKIE_NAME)
    return resp


# --- Dashboard ---------------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def tableau_de_bord(
    request: Request, session: Session = Depends(get_session), user: CurrentUser = Depends(lecteur)
) -> HTMLResponse:
    data = ops.dashboard(session)
    data["seuil_qualite"] = effective_settings(session, get_settings()).quality_threshold
    classes = dict(
        session.execute(
            select(m.Diagnostic.classe, func.count())
            .where(m.Diagnostic.type_diagnostic == "DPE", m.Diagnostic.statut == "actif")
            .group_by(m.Diagnostic.classe)
        ).all()
    )
    return render(request, "tableau.html", user, d=data, classes=classes)


# --- Deposit & tracking ------------------------------------------------------------------


@router.get("/depot", response_class=HTMLResponse)
def page_depot(request: Request, user: CurrentUser = Depends(relecteur)) -> HTMLResponse:
    return render(request, "depot.html", user, resultats=None, inbox=str(get_settings().inbox_dir))


@router.post("/depot", response_class=HTMLResponse)
async def depot(
    request: Request,
    fichiers: list[UploadFile] = File(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> HTMLResponse:
    resultats = []
    for f in fichiers:
        content = await f.read()
        try:
            res = deposit(session, f.filename or "rapport.pdf", content, user.login, get_settings())
            session.commit()
            resultats.append(
                {
                    "fichier": f.filename,
                    "action": res.action,
                    "message": res.message,
                    "id": res.rapport.id,
                }
            )
        except DepotRefuse as exc:
            session.rollback()
            resultats.append({"fichier": f.filename, "action": "refuse", "message": str(exc)})
    return render(
        request, "depot.html", user, resultats=resultats, inbox=str(get_settings().inbox_dir)
    )


def _suivi_data(session: Session, statut: str | None, q: str | None) -> dict[str, Any]:
    query = select(m.Rapport).order_by(m.Rapport.maj_le.desc()).limit(300)
    if statut == "action":
        query = query.where(m.Rapport.statut.in_(ACTION_REQUISE))
    elif statut:
        query = query.where(m.Rapport.statut == statut)
    if q:
        query = query.where(m.Rapport.fichier_source.ilike(f"%{q}%"))
    rows = session.scalars(query).all()
    counts = dict(
        session.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
    )
    total = sum(counts.values())
    return {
        "rapports": rows,
        "counts": counts,
        "total": total,
        "statut": statut or "",
        "q": q or "",
    }


@router.get("/suivi", response_class=HTMLResponse)
def suivi(
    request: Request,
    statut: str | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> HTMLResponse:
    data = _suivi_data(session, statut, q)
    name = "_suivi_table.html" if request.headers.get("hx-request") else "suivi.html"
    return render(request, name, user, **data)


@router.get("/rapports/{rapport_id:int}", response_class=HTMLResponse)
def rapport(
    request: Request,
    rapport_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    r = session.get(m.Rapport, rapport_id)
    if r is None:
        return back("/suivi", erreur=f"Rapport n° {rapport_id} introuvable.")
    journal = session.scalars(
        select(m.Journal).where(m.Journal.rapport_id == r.id).order_by(m.Journal.id)
    ).all()
    diagnostics = session.scalars(select(m.Diagnostic).where(m.Diagnostic.rapport_id == r.id)).all()
    return render(request, "rapport.html", user, r=r, journal=journal, diagnostics=diagnostics)


# --- Review -------------------------------------------------------------------------------


@router.get("/revue", response_class=HTMLResponse)
def revue_file(
    request: Request,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> HTMLResponse:
    rows = session.scalars(
        select(m.Rapport)
        .where(m.Rapport.statut == Statut.REVIEW_REQUIRED.value)
        .order_by(m.Rapport.id)
    ).all()
    return render(
        request,
        "revue_file.html",
        user,
        rapports=rows,
        triage=rv.triage(session),
        now=m.utcnow(),
        choix=rv.LIBELLES_CHOIX,
    )


@router.get("/revue/suivant")
def revue_suivant(
    apres: int | None = None,
    info: str | None = None,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Response:
    nxt = rv.next_report(session, user.login, apres)
    if nxt is None:
        return back("/revue", info=(info + " " if info else "") + "La file de revue est vide.")
    return back(f"/revue/{nxt}", info=info)


@router.get("/revue/{rapport_id:int}", response_class=HTMLResponse)
def revue_ecran(
    request: Request,
    rapport_id: int,
    reprendre: bool = False,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Response:
    r = session.get(m.Rapport, rapport_id)
    if r is None or r.statut != Statut.REVIEW_REQUIRED:
        return back("/revue", erreur=f"Le rapport n° {rapport_id} n'est plus en revue.")
    verrou_erreur = None
    try:
        rv.acquire_lock(session, rapport_id, user.login, get_settings(), reprendre=reprendre)
    except rv.RevueVerrouillee as exc:
        verrou_erreur = str(exc)
    session.expire_all()
    r = session.get(m.Rapport, rapport_id)
    assert r is not None
    return render(
        request,
        "revue.html",
        user,
        r=r,
        ecran=rv.review_screen(session, r),
        verrou_erreur=verrou_erreur,
        choix=rv.LIBELLES_CHOIX,
    )


@router.post("/revue/{rapport_id:int}")
async def revue_decider(
    request: Request, rapport_id: int, user: CurrentUser = Depends(relecteur)
) -> Response:
    form = await request.form()
    decisions: list[rv.Decision] = []
    for key in form:
        if not key.startswith("choix_"):
            continue
        i = key.removeprefix("choix_")
        choix = str(form[key])
        if not choix:
            continue
        decisions.append(
            rv.Decision(
                champ=str(form[f"champ_{i}"]),
                choix=rv.Choix(choix),
                valeur_ia=str(form.get(f"ia_{i}") or "") or None,
                valeur_reference=str(form.get(f"ref_{i}") or "") or None,
                valeur_saisie=str(form.get(f"saisie_{i}") or "") or None,
            )
        )
    for key in form:
        if key.startswith("manuel_") and str(form[key]).strip():
            champ = key.removeprefix("manuel_")
            decisions.append(rv.Decision(champ, rv.Choix.MANUEL, valeur_saisie=str(form[key])))
    try:
        res = rv.apply_decisions(session_factory(), rapport_id, user.login, decisions, _settings())
    except rv.RevueError as exc:
        return back(f"/revue/{rapport_id}", erreur=str(exc))
    msg = res.message
    if res.alias_crees:
        from diagbase.web.templating import champ_label

        lisibles = []
        for a in res.alias_crees:
            champ, _, reste = a.partition(" : ")
            lisibles.append(f"{champ_label(champ).lower()} {reste}")
        msg += " Variante mémorisée : " + " ; ".join(lisibles) + "."
    return back(f"/revue/suivant?apres={rapport_id}&info={quote(msg)}")


@router.post("/revue/{rapport_id:int}/forcer")
def revue_forcer(
    rapport_id: int, motif: str = Form(""), user: CurrentUser = Depends(relecteur)
) -> Response:
    try:
        res = rv.force_validate(session_factory(), rapport_id, user.login, motif, _settings())
    except rv.RevueError as exc:
        return back(f"/revue/{rapport_id}", erreur=str(exc))
    return back(f"/revue/suivant?apres={rapport_id}&info={quote(res.message)}")


@router.post("/revue/{rapport_id:int}/relancer")
def revue_relancer(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> Response:
    try:
        rv.relancer(session, rapport_id, user.login)
    except rv.RevueError as exc:
        return back(f"/rapports/{rapport_id}", erreur=str(exc))
    return back(
        f"/revue/suivant?apres={rapport_id}", info=f"Rapport n° {rapport_id} relancé en extraction."
    )


@router.post("/revue/{rapport_id:int}/rejeter")
def revue_rejeter(
    rapport_id: int,
    motif: str = Form(""),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(relecteur),
) -> Response:
    if len(motif.strip()) < 3:
        return back(f"/revue/{rapport_id}", erreur="Indiquez le motif du rejet.")
    try:
        rv.rejeter(session, rapport_id, user.login, motif.strip())
    except rv.RevueError as exc:
        return back(f"/revue/{rapport_id}", erreur=str(exc))
    return back(f"/revue/suivant?apres={rapport_id}", info=f"Rapport n° {rapport_id} rejeté.")


@router.post("/revue/{rapport_id:int}/liberer")
def revue_liberer(
    rapport_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(relecteur)
) -> Response:
    rv.release_lock(session, rapport_id, user.login)
    return back("/revue", info=f"Rapport n° {rapport_id} libéré.")


@router.post("/revue/lot")
def revue_lot(
    champ: str = Form(...),
    valeur_ia: str = Form(""),
    valeur_reference: str = Form(""),
    choix: str = Form(...),
    user: CurrentUser = Depends(relecteur),
) -> Response:
    try:
        res = rv.decide_group(
            session_factory(),
            champ,
            valeur_ia or None,
            valeur_reference or None,
            rv.Choix(choix),
            user.login,
            _settings(),
        )
    except (rv.RevueError, ValueError) as exc:
        return back("/revue", erreur=str(exc))
    return back("/revue", info=res["message"])


# --- Questions -----------------------------------------------------------------------------


def _expert_filters(form: Any) -> list[Filtre]:
    filtres = []
    for i in range(6):
        col = str(form.get(f"colonne_{i}") or "")
        if not col:
            continue
        op = str(form.get(f"operateur_{i}") or "=")
        val = str(form.get(f"valeur_{i}") or "")
        valeur: Any = [v.strip() for v in val.split(";") if v.strip()] if op == "parmi" else val
        filtres.append(Filtre(colonne=col, operateur=op, valeur=valeur or None))
    return filtres


@router.get("/recherche", response_class=HTMLResponse)
def page_recherche(
    request: Request, session: Session = Depends(get_session), user: CurrentUser = Depends(lecteur)
) -> HTMLResponse:
    return render(
        request,
        "recherche.html",
        user,
        historique=historique(session, user.login, user.has(Role.ADMIN), 15),
        colonnes=VIEW_COLUMNS,
        operateurs=OPERATEURS,
        exemples=[
            "Quels DPE sont classés F ou G ?",
            "Diagnostics électricité avec anomalies à Valbrune",
            "Combien de diagnostics expirent dans 3 mois ?",
            "Amiante présente par ville",
        ],
    )


@router.post("/recherche", response_class=HTMLResponse)
async def recherche(
    request: Request, session: Session = Depends(get_session), user: CurrentUser = Depends(lecteur)
) -> HTMLResponse:
    form = await request.form()
    question = str(form.get("question") or "")
    retenues: list[FiltreTexte] | None = None
    if form.get("choix_variantes"):
        retenues = []
        for v in form.getlist("variante"):
            col, _, val = str(v).partition("::")
            retenues.append(FiltreTexte(col, val))
    rep = ask(
        session, _engine(session), question, user.login, get_settings(), variantes_retenues=retenues
    )
    return render(request, "_resultats.html", user, rep=rep)


@router.post("/recherche/expert", response_class=HTMLResponse)
async def recherche_expert(
    request: Request, session: Session = Depends(get_session), user: CurrentUser = Depends(lecteur)
) -> HTMLResponse:
    form = await request.form()
    try:
        filtres = _expert_filters(form)
    except ValueError as exc:
        return render(request, "_resultats.html", user, rep=None, erreur_expert=str(exc))
    rep = run_expert(session, _engine(session), filtres, user.login, get_settings())
    return render(request, "_resultats.html", user, rep=rep)


@router.post("/recherche/rejouer/{requete_id}", response_class=HTMLResponse)
def recherche_rejouer(
    request: Request,
    requete_id: int,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> HTMLResponse:
    try:
        rep = rejouer(
            session, _engine(session), requete_id, user.login, user.has(Role.ADMIN), get_settings()
        )
    except RejeuError as exc:
        return render(request, "_resultats.html", user, rep=None, erreur_expert=str(exc))
    return render(request, "_resultats.html", user, rep=rep)


@router.get("/recherche/export/{requete_id}")
def recherche_export(
    requete_id: int,
    format: str = "csv",
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    try:
        rep = rejouer(
            session, _engine(session), requete_id, user.login, user.has(Role.ADMIN), get_settings()
        )
    except RejeuError as exc:
        return back("/recherche", erreur=str(exc))
    if not rep.ok or rep.resultat is None:
        return back("/recherche", erreur=rep.motif or "Export impossible.")
    prov = {
        "question": rep.question,
        "reformulation": f"rejeu de la requête n° {requete_id}",
        "sql": rep.sql,
        "exécutée le": rep.execute_le,
        "par": user.login,
        "lignes": rep.resultat.nb_lignes,
    }
    if format == "xlsx":
        content, media = to_xlsx(rep.resultat, prov), XLSX_MEDIA_TYPE
    else:
        content, media, format = to_csv(rep.resultat, prov), CSV_MEDIA_TYPE, "csv"
    return Response(
        content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="diagbase_requete_{requete_id}.{format}"'
        },
    )


# --- Administration -------------------------------------------------------------------------


@router.get("/admin", response_class=HTMLResponse)
def page_admin(
    request: Request, session: Session = Depends(get_session), user: CurrentUser = Depends(admin)
) -> HTMLResponse:
    return render(
        request,
        "admin.html",
        user,
        autotest=ops.selftest(session, get_settings()),
        parametres=effective_settings(session, get_settings()),
        alias=session.scalars(select(m.Alias).order_by(m.Alias.nb_utilisations.desc())).all(),
        doublons=ops.find_duplicate_biens(session),
        utilisateurs=session.scalars(select(m.Utilisateur).order_by(m.Utilisateur.login)).all(),
        journal=session.scalars(select(m.Journal).order_by(m.Journal.id.desc()).limit(60)).all(),
        roles=[r.value for r in Role],
        standardisables=list(ops.STANDARDISABLE),
        apercu=None,
    )


@router.post("/admin/parametres")
def admin_parametres(
    seuil_qualite: int = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    from diagbase.api.exploitation import SEUIL_MAX, SEUIL_MIN

    if not SEUIL_MIN <= seuil_qualite <= SEUIL_MAX:
        return back(
            "/admin", erreur=f"Le seuil doit être compris entre {SEUIL_MIN} et {SEUIL_MAX}."
        )
    avant = effective_settings(session, get_settings()).quality_threshold
    row = session.get(m.Parametre, "seuil_qualite") or m.Parametre(cle="seuil_qualite", valeur="")
    row.valeur = str(seuil_qualite)
    session.add(row)
    ops.journal(
        session, None, "configuration", user.login, f"seuil qualité : {avant} → {seuil_qualite}"
    )
    session.commit()
    return back("/admin", info=f"Seuil qualité : {avant} → {seuil_qualite}.")


@router.post("/admin/alias/{alias_id}/supprimer")
def admin_alias_supprimer(
    alias_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(admin)
) -> Response:
    a = session.get(m.Alias, alias_id)
    if a is None:
        return back("/admin", erreur="Alias introuvable.")
    contenu = f"{a.champ} : « {a.valeur_variante} » → « {a.valeur_canonique} »"
    session.query(m.DecisionRevue).filter(m.DecisionRevue.alias_id == alias_id).update(
        {"alias_id": None}
    )
    session.delete(a)
    ops.journal(session, None, "alias", user.login, f"alias n° {alias_id} supprimé ({contenu})")
    session.commit()
    return back("/admin", info=f"Alias supprimé : {contenu}.")


@router.post("/admin/fusionner")
def admin_fusionner(
    source_id: int = Form(...),
    cible_id: int = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    try:
        res = ops.fusionner_biens(session, source_id, cible_id, user.login)
    except ValueError as exc:
        return back("/admin", erreur=str(exc))
    session.commit()
    return back(
        "/admin",
        info=f"Bien n° {source_id} fusionné dans n° {cible_id} : "
        f"{res['deplaces']} diagnostic(s) déplacé(s), {res['fusionnes']} fusionné(s).",
    )


@router.post("/admin/standardiser", response_class=HTMLResponse)
def admin_standardiser(
    request: Request,
    champ: str = Form(...),
    variante: str = Form(...),
    canonique: str = Form(...),
    appliquer: str = Form(""),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    try:
        # No reason field here: two different cadastral references are refused (the React
        # screen offers the confirmation with a reason).
        verifier_alias_cadastre(champ, variante, canonique)
        res = ops.standardise(session, champ, variante, canonique, user.login, bool(appliquer))
    except ValueError as exc:
        return back("/admin", erreur=str(exc))
    session.commit()
    if res["applique"]:
        return back(
            "/admin",
            info=f"{res['lignes_concernees']} ligne(s) standardisée(s) ; "
            "un alias corrigera aussi les prochains rapports.",
        )
    return back(
        "/admin",
        info=f"Aperçu : {res['lignes_concernees']} ligne(s) seraient modifiées "
        f"(« {variante} » → « {canonique} »). Cochez « appliquer » pour confirmer.",
    )


def _compte_action(fn: Any, session: Session, ok: str) -> Response:
    from diagbase.comptes import CompteError

    try:
        fn()
    except CompteError as exc:
        session.rollback()
        return back("/admin#droits", erreur=str(exc))
    session.commit()
    return back("/admin#droits", info=ok)


@router.post("/admin/utilisateurs/creer")
def admin_creer_compte(
    login: str = Form(...),
    nom: str = Form(...),
    role: str = Form("lecteur"),
    mot_de_passe: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    from diagbase.comptes import create_user

    return _compte_action(
        lambda: create_user(session, login, nom, Role(role), mot_de_passe, user.login),
        session,
        f"Compte « {login.strip().lower()} » créé ; il devra changer son mot de passe "
        "à la première connexion.",
    )


@router.post("/admin/utilisateurs/reinitialiser")
def admin_reset_mdp(
    login: str = Form(...),
    mot_de_passe: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    from diagbase.comptes import reset_password

    return _compte_action(
        lambda: reset_password(session, login, mot_de_passe, user.login),
        session,
        f"Mot de passe de {login} réinitialisé ; il devra le changer à la prochaine connexion.",
    )


@router.post("/admin/utilisateurs/{login}")
def admin_role(
    login: str,
    role: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    from diagbase.comptes import set_role

    return _compte_action(
        lambda: set_role(session, login, Role(role), user.login),
        session,
        f"{login} a maintenant le rôle {role}.",
    )


@router.post("/admin/utilisateurs/{login}/actif")
def admin_actif(
    login: str,
    actif: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> Response:
    from diagbase.comptes import set_active

    on = actif == "1"
    return _compte_action(
        lambda: set_active(session, login, on, user.login),
        session,
        f"Compte {login} {'réactivé' if on else 'désactivé'}.",
    )


# --- My account ---------------------------------------------------------------------------


@router.get("/compte", response_class=HTMLResponse)
def page_compte(request: Request, user: CurrentUser = Depends(lecteur)) -> Response:
    if not user.compte_connu:
        return back("/connexion", erreur="Connectez-vous pour gérer votre compte.")
    return render(request, "compte.html", user)


@router.post("/compte")
def compte_mdp(
    actuel: str = Form(...),
    nouveau: str = Form(...),
    confirmation: str = Form(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(lecteur),
) -> Response:
    from diagbase.comptes import CompteError, change_password

    if not user.compte_connu:
        return back("/connexion", erreur="Connectez-vous pour gérer votre compte.")
    if nouveau != confirmation:
        return back("/compte", erreur="La confirmation ne correspond pas au nouveau mot de passe.")
    try:
        change_password(session, user.login, actuel, nouveau)
    except CompteError as exc:
        session.rollback()
        return back("/compte", erreur=str(exc))
    session.commit()
    return back("/", info="Mot de passe changé.")


@router.post("/admin/archiver")
def admin_archiver(
    session: Session = Depends(get_session), user: CurrentUser = Depends(admin)
) -> Response:
    n = archive_committed(session, get_settings(), user.login)
    return back("/admin", info=f"{n} rapport(s) archivé(s).")
