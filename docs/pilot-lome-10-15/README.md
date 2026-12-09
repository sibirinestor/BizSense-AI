# Pilote BizSense AI — Lomé, 10 à 15 commerçants

Kit de préparation pour un pilote fermé. **Rien n'est contacté, déployé, facturé ni activé par ce document.** Aucun commerçant réel ni donnée personnelle n'est utilisé pour les tests automatisés.

- [Description du pilote](PILOT_DESCRIPTION.md)
- [Critères de sélection](SELECTION_CRITERIA.md)
- [Onboarding](ONBOARDING.md)
- [Guide commerçant](USER_GUIDE.md)
- [Questionnaire](QUESTIONNAIRE.md)
- [Support](SUPPORT.md)
- [Politique de données](DATA_POLICY.md)
- [Indicateurs et mesure](INDICATEURS.md)
- [Publication LinkedIn](LINKEDIN_POST.md)
- [Script vidéo](VIDEO_SCRIPT.md)

## Conditions avant ouverture

1. Revue humaine des correctifs et tests locaux ; aucune fusion `main` / `dev`, aucun déploiement production demandé ici.
2. Environnement pilote séparé ; production non touchée ; secrets non modifiés.
3. Sauvegarde chiffrée hors site + restauration testée sur la base réellement utilisée ; destination et surveillance choisies. Une vérification technique isolée ne suffit pas.
4. Modèles principal `anthropic/claude-haiku-5-5`, secondaire `google/gemini-3.8-flash`, budgets IA plafonnés, prix réels configurés, coût par commerce mesuré. Aucun changement de modèle.
5. Consentement explicite par commerçant ; politique de données validée ; canal de support et responsable désignés.
6. Retention, droits d'accès/correction/suppression, DPA prestataires et limites documentés et acceptés.
7. Bot WhatsApp disponible *ou* onboarding web suffisant ; WhatsApp réel non testé si `linked:false`.
8. Proactivité et voix séparément opt-in ; démonstrations sur données synthétiques.
9. Arbitrage humain des ambiguïtés produit (notamment D1, D4, D5) ; aucune convention inventée.
10. Critères d'arrêt testés : perte de données, fuite inter-commerce, écriture non confirmée, montant erroné confirmé, indisponibilité sauvegarde.
