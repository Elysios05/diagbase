# Équipe Interface (API + écrans)

**Mission** : l'API FastAPI, les rôles vérifiés côté serveur, et les écrans (dépôt, suivi, revue, questions,
tableau de bord) en HTMX + Jinja.
**Dossiers** : `diagbase/api/`, `diagbase/web/`. Tests : `tests/interface/`.
**Spec** : §8, §9 (et les écrans de §6, §7).

## À faire (par priorité)
1. Application FastAPI, authentification simple (comptes de démo), dépendance `require_role(Role.X)`.
   **Un test vérifie que chaque endpoint déclare son rôle** ; compte inconnu = `DEFAULT_ROLE`.
2. Dépôt de PDF + liste des rapports par état.
3. Écran de revue : par champ en désaccord, valeur IA vs référence + extrait du PDF, les 4 décisions, message
   « N autres rapports corrigés grâce à votre décision » (ou l'avertissement si l'étape 2 a échoué).
4. Écran de questions : reformulation, tableau, complétude, export.
5. Tableau de bord : volumes par état, taux de validation auto, file de revue, coût IA estimé ; health check,
   auto-test, journal.
6. Administration : fusion d'entités, doublons (avec mesure avant correction), standardisation d'un champ,
   archivage.

## Contrats utilisés
`Role`, `DEFAULT_ROLE`, `ReportStatus`, `ReviewService`, `QuestionAnswerer`, `Answer`.

## Questions à poser à Alexandre
Style visuel (proposer 2–3 maquettes avec captures) ; textes de l'interface.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
