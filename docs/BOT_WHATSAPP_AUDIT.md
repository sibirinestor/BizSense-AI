# Audit et amélioration du bot WhatsApp BizSense AI

Date : 8 décembre 2026. Périmètre : backend FastAPI (`backend/`), gateway
Baileys (`services/whatsapp-gateway/`), et les surfaces web qui alimentent le
même moteur conversationnel. Méthode : exploration complète du dépôt en
quatre axes (architecture des webhooks, moteur conversationnel, fiabilité
financière, voix/sécurité/tests), puis corrections ciblées à faible risque.
Aucune réécriture d'architecture, aucun changement de fournisseur IA, aucune
migration dans cette intervention.

## 1. Architecture constatée

- **Entrée unique** : `process_inbound_message` (`services/message_processor.py`)
  sert les canaux WhatsApp Cloud, Baileys, web texte et web vocal. Le routage
  d'intention est une chaîne de précédence codée en dur dans `_handle_turn` :
  commande de langue, reprise de consultation, états d'attente (confirmation,
  correction, clarification), annulation de dernière opération, menu et
  conversations simples, refus des déclarations de solde, vente
  conversationnelle, planificateur IA optionnel (lecture seule), consultations
  déterministes, puis extracteur de transactions.
- **Extraction** : déterministe (règles françaises) pour les opérations
  génériques ; fournisseur IA pour les ventes produits (simulé par défaut,
  OpenAI ou Rodium avec repli déterministe pour Rodium). Le backend recalcule
  toujours la sémantique (montant payé, prix unitaire ou total, dates
  explicites uniquement) et ne fait jamais confiance aux champs manquants
  annoncés par le modèle.
- **Confirmations** : table `pending_confirmations` (validité 30 minutes,
  expiration paresseuse à l'accès), trois types (aperçu de transaction,
  aperçu de vente, annulation). Contrôles par conversation et par commerce,
  boutons interactifs préfixés par l'identifiant de l'attente, anciens
  boutons rejetés sans toucher à l'aperçu courant.
- **Finances** : primitive unique d'écriture comptable partagée par les trois
  chemins d'écriture, deltas calculés par des règles déterministes, verrous
  de ligne sur PostgreSQL, clés d'idempotence uniques en base, audits écrits
  dans la même transaction. Les transferts internes sont neutres pour le
  revenu et la dépense dans tous les agrégats vérifiés.
- **Canaux** : webhook Meta signé HMAC-SHA256 avec allégation de déduplication
  avant traitement et rejeu après incident ; gateway Baileys authentifiée par
  jeton interne dédié avec limiteurs ; mode hybride où les textes partent par
  Baileys et les interactifs par la Cloud API sans doublon.

## 2. Diagnostic

### Problèmes constatés et risques financiers

1. **La valeur `hybrid` était inutilisable en production.** La validation de
   démarrage acceptait uniquement `simulated`, `cloud` et `meta`, alors que
   la sélection de fournisseur, le webhook et les routes internes implémentent
   `hybrid` et `baileys`. Choisir `hybrid` après l'enregistrement Meta du
   numéro aurait fait échouer le démarrage du backend.
2. **Double confirmation simultanée d'une vente possible.** Le chemin de
   confirmation d'un aperçu de vente ne prenait pas de verrou de ligne sur
   l'attente, contrairement au chemin des transactions. Deux confirmations
   simultanées via l'API pouvaient créer deux ventes (les verrous en mémoire
   par expéditeur ne protègent que le canal conversationnel mono-instance).
3. **Corrections naturelles incohérentes.** « C'était une dépense de
   transport » échouait sans les mots littéraux « type » et « catégorie » ;
   « pas 25 000 mais 30 000 » gardait le premier montant ; « espèces, pas
   Flooz » choisissait Mobile Money par priorité de détection ; côté vente,
   « je voulais dire Flooz » sans montant et « c'était 30 000 » en phrase
   naturelle étaient rejetés sur un aperçu propre. Après une correction
   réussie, l'état revenant en confirmation ignorait les corrections par
   mots-clés sans marqueur.
4. **Aperçus et récapitulatifs perfectibles** : en-têtes avec tiret long,
   catégories affichées en codes internes (`frais_mobile_money`,
   `retrait_personnel`), transfert sans l'explication « ni vente ni dépense »,
   confirmation de transaction réduite à « C'est enregistré » sans rappel du
   montant ni du moyen de paiement, montants absents affichés avec un tiret.

### Risques fonctionnels restants (non traités ici, voir section 5)

- Envoi du message WhatsApp avant le commit de la base sur le canal Cloud :
  si le processus meurt entre l'envoi accepté par Meta et le commit, le rejeu
  de récupération peut renvoyer la réponse en double.
- En mode hybride, les accusés de livraison Meta sont acquittés puis ignorés :
  aucun suivi de livraison pour les interactifs envoyés par la Cloud API.
- Verrous de sérialisation par expéditeur en mémoire uniquement : deux
  instances du backend peuvent traiter en parallèle les messages d'un même
  commerçant.
- Aucune contrainte « une seule attente active par conversation » : une
  ancienne attente reste confirmable par identifiant via l'API jusqu'à son
  expiration paresseuse.
- Course au stock sur les produits suivis (lecture puis écriture sans verrou
  de ligne produit) et modification directe des quantités sans mouvement de
  stock audité via l'API produits.
- Correspondance d'idempotence faible sur quelques replays (même clé avec un
  moyen de paiement ou un sens de transfert différent renvoie l'ancien
  enregistrement comme succès).
- Double source de vérité pour le chiffre d'affaires selon le canal de saisie
  (ventes issues du catalogue contre transactions manuelles) dans les
  analyses d'intelligence d'affaires.
- Expiration des attentes paresseuse uniquement, et remboursements
  conversationnels appliqués à la plus ancienne créance ouverte du client.

### Sécurité et voix : état constaté

- Webhook Meta : vérification du jeton en temps constant, signature HMAC
  vérifiée avant analyse, limite de taille, limitation de débit, déduplication
  par identifiant de message Meta.
- Gateway Baileys : jeton interne dédié distinct du secret du proxy, longueur
  minimale exigée, garde-fou d'activation explicite.
- Isolation par commerce systématique côté API avec réponses uniformes ne
  révélant pas l'existence des données d'autrui ; validation de démarrage
  stricte en production pour les secrets.
- Journalisation avec rédaction centrale des secrets, contenus de messages,
  montants et numéros ; les journaux d'accès ne gardent que les gabarits de
  routes.
- Audio vocal : jamais persisté sur disque ni en base sur aucun canal,
  transcription originale conservée verbatim séparément du texte normalisé.
- Langues : le français est la seule langue validée de bout en bout. L'anglais
  couvre l'aide simple. L'éwé et le mina sont des préférences reconnues dont
  les réponses restent en français, les indices de langue envoyés au
  transcripteur sont limités à `fr`/`en`, et le corpus d'évaluation éwé/mina
  est fictif (phrases sans montants). Aucun fournisseur déployé n'est validé
  pour l'éwé ou le mina à ce jour.

## 3. Améliorations effectuées dans cette intervention

- **Démarrage** (`main.py`, `health.py`) : les valeurs `hybrid` et `baileys`
  sont acceptées par la validation de démarrage, avec les mêmes exigences que
  `cloud` pour l'hybride (identifiants Meta, secret d'application, jeton de
  vérification) et un jeton interne Baileys d'au moins 32 caractères pour
  `baileys` et `hybrid`. Le template OTP Meta n'est plus exigé en hybride
  quand les codes partent par la gateway Baileys. L'indicateur de santé
  rapporte la Cloud API prête aussi en mode hybride.
- **Notification worker** (`notification_worker.py`) : garde contre les
  fournisseurs sans méthode d'envoi de template (repli texte sûr au lieu
  d'une erreur d'attribut).
- **Verrou de confirmation de vente** (`sale_conversation_service.py`) : la
  confirmation et l'annulation d'un aperçu de vente verrouillent désormais la
  ligne d'attente avant relecture du statut, comme le chemin des
  transactions. Chaque interaction de clarification ou de correction
  prolonge la validité de 30 minutes.
- **Corrections conversationnelles de transaction**
  (`confirmation_service.py`) : changement de type sans le mot « type »
  (avec nettoyage du client quand on quitte un type à crédit), catégorie
  déduite des mots du métier (« dépense de transport »), montants niés
  résolus (« pas 25 000 mais 30 000 » garde 30 000), moyen de paiement nié
  résolu (« espèces, pas Flooz » choisit les espèces). Le routage dans
  l'état de confirmation reconnaît de nouveau les mots-clés de correction
  après une première correction réussie (`message_processor.py`).
- **Corrections conversationnelles de vente**
  (`sale_conversation_service.py`) : phrase naturelle de montant acceptée
  (« c'était 30 000 », « je voulais dire ... ») dans la même sémantique que
  le montant nu existant ; correction du seul moyen de paiement sans montant
  (« je voulais dire Flooz, pas espèces »), avec la même résolution des
  négations.
- **Aperçus et récapitulatifs** : en-tête d'aperçu sans tiret long,
  catégories internes traduites en libellés commerçants, ligne explicative
  pour les transferts internes, montants et quantités absents affichés en
  texte (« Non précisé ») au lieu d'un tiret, mention « Catalogue : relié »
  conservée sans le jargon de stock entre parenthèses, et récapitulatif
  après confirmation de transaction détaillant chaque opération écrite
  (type, montant, moyen de paiement) au lieu d'un simple accusé.

## 4. Tests

- Baseline avant intervention, suites ciblées du bot : 56 tests passés.
- Nouveaux scénarios exacts (`test_bot_audit_scenarios.py`, 5 tests) :
  transfert caisse vers Flooz confirmé comptabilisé en interne avec soldes
  des deux comptes vérifiés en base ; vente à crédit de 15 000 confirmée puis
  remboursement de 5 000 avec reste dû de 10 000 vérifié sur la créance ;
  correction « dépense de transport » appliquée puis confirmée en écriture
  réelle ; corrections par mots-clés répétées sans repasser par « modifier »
  puis annulation sans écriture ; correction de moyen de paiement en phrase
  naturelle sur une vente puis annulation sans vente créée.
- Tests de validation de démarrage ajoutés (`test_phase12b_security_hardening.py`) :
  hybride accepté avec réglages complets, hybride refusé sans identifiant de
  numéro, baileys refusé sans jeton interne suffisant.
- Régression : intégration conversationnelle, confirmations, ventes
  conversationnelles et produits libres, parsing de réponses, hebdomadaire et
  assistant, finalisation vocale, corrections vocales, clarté des paiements,
  pipeline de conversation.

## 5. Problèmes non résolus

- **Enregistrement Meta du numéro** : en attente du parcours de coexistence
  (confirmation dans l'application WhatsApp Business du téléphone du bot) et
  du déploiement manuel du backend sur Render. Le script d'enregistrement en
  une seule demande existe dans la PR #46 ; la fusion de cette PR et le
  déploiement Render restent à faire. Prérequis compte GitHub : l'e-mail du
  compte doit être vérifié pour pouvoir fusionner et pousser.
- **Verrous multi-instances** : la sérialisation par expéditeur reste en
  mémoire de processus. Deux instances du backend peuvent encore traiter en
  parallèle les messages d'un même commerçant (le verrou de ligne ajouté sur
  les confirmations de vente couvre la double confirmation, pas l'ordre des
  messages).
- **Envoi avant commit sur le canal Cloud** : le risque de réponse dupliquée
  après incident entre l'envoi Meta et le commit subsiste ; la protection
  actuelle repose sur les clés d'idempotence des écritures.
- **Accusés de livraison en hybride** : les statuts Meta sont acquittés puis
  ignorés pour ne pas traiter en double ; aucun suivi de livraison des
  interactifs Cloud.
- **Course au stock** et quantités modifiables sans mouvement audité via
  l'API produits ; achats de stock non reliés aux mouvements d'inventaire.
- **Charnière métier** : les remboursements conversationnels soldent la plus
  ancienne créance du client, sans choix possible entre plusieurs factures.
- **Éwé et mina** : transcripteur non validé pour ces langues, réponses
  toujours en français, corpus d'évaluation à construire avec de vrais
  enregistrements avant toute promesse.
- **Planificateur et extraction IA** désactivés par défaut dans la
  configuration livrée ; les activer demande une évaluation dédiée sur le
  corpus français existant.

## 6. Migrations

Aucune migration dans cette intervention. Aucune variable d'environnement
nouvelle : les valeurs `hybrid` et `baileys` déjà prévues par le code de
sélection de fournisseur sont simplement rendues utilisables au démarrage.

## 7. Recommandations de mise en production

1. Vérifier l'e-mail du compte GitHub, fusionner les PR ouvertes restantes
   (enregistrement Meta et alignement des sections), puis déployer le
   backend manuellement sur Render pour les services de production et de
   test (le déploiement automatique est désactivé ; le service de test suit
   encore son ancienne branche dans sa configuration).
2. Terminer la connexion du numéro en coexistence depuis la page prévue,
   avec le téléphone du bot à portée de main, puis vérifier côté API que le
   numéro est enregistré et abonner l'application au webhook.
3. Basculer le backend en `WHATSAPP_PROVIDER=hybrid` sur Render et redéployer
   manuellement : textes par Baileys, boutons natifs par la Cloud API.
   Tester bout en bout avec un vrai compte commerçant avant tout usage réel.
4. Activer un contrôle périodique d'intégrité des soldes en production
   (le service existe mais n'est appelé que par les tests) avec alerte en
   cas d'écart entre solde stocké et solde théorique.
5. Lancer la suite de concurrence PostgreSQL en continu
   (`BIZSENSE_TEST_POSTGRES_URL`) pour couvrir les verrous réels, et étendre
   ces tests au stock et à la confirmation de vente simultanée multi-instance.
6. Construire un vrai corpus éwé et mina transcrits à la main avant de
   promettre ces langues ; évaluer les fournisseurs sur ce corpus avec le
   harnais hors ligne existant.

## 8. Maturité avant / après

| Axe | Avant | Après cette intervention |
| --- | --- | --- |
| Fiabilité financière séquentielle | Bonne : écritures atomiques, idempotence, transferts neutres vérifiés | Inchangée, avec confirmation de vente verrouillée en plus |
| Conversation et corrections | Moyenne : état d'attente bien construit, corrections naturelles partielles | Bonne sur les corrections de montant, type, catégorie et paiement avec négations |
| Aperçus et récapitulatifs | Moyenne : jargon interne et tirets longs résiduels | Bonne : libellés commerçants, explication des transferts, récapitulatif détaillé |
| Exploitation et canaux | Fragile : `hybrid` démarré impossible malgré le code qui le gérait | Bonne pour un déploiement mono-instance documenté ; multi-instance toujours limité |
| Voix et langues | Français fonctionnel, éwé et mina non validés | Inchangé, écart documenté avec corpus à construire |
| Sécurité | Bonne : signatures, isolation, rédaction des journaux | Inchangée, garde template du worker en plus |
