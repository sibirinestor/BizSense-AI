# Audit de proactivité — Assistant WhatsApp (Mission 10)

## 1. Ce qui existe (data-grounded, lecture seule)

`whatsapp_proactive_engine.py` calcule des `ProactiveSuggestion` à partir du backend :
- Stock faible (fait, seuil explicite)
- Créances en attente / en retard (fait)
- Baisse ventes vs même jour semaine précédente (fait)
- Variation ventes jour/jour (fait)
- Dépenses inhabituelles vs hier (hypothèse explicite, ratio 1.5)
- Produit le plus vendu (fait)
- Écart de caisse (fait)
- Données manquantes (fait)
- Résumé quotidien disponible (fait)

Chaque suggestion porte `basis` ∈ {fact, estimate, hypothesis}, des `facts` et un `action_hint`. Aucune tendance n'est inventée ; une suggestion n'apparaît que si les chiffres existent. Les notifications réutilisent `notification_service` + consentement WhatsApp explicite (`whatsapp_consent`), désactivable, non intrusif, dédupliqué par jour (`dedup_key`).

## 2. Ce qui manque (gaps)

- **Pas d'intention conversationnelle** : aucun chemin dans `_handle_turn` n'appelle `answer_whatsapp_proactive`. L'utilisateur ne peut pas déclencher les suggestions par message.
- **Pas de commande consentement** : `set_whatsapp_proactive_consent` n'est exposé par aucune phrase ("activer les alertes", "désactiver").
- **Pas de déclenchement planifié** : aucun job/cron dans le pipeline inbound n'appelle `notify_whatsapp_proactive`. Les notifications ne sont créées que si un appelant externe les déclenche.
- **Consentement par défaut False** : aucune notification proactive n'est envoyée tant qu'un consentement n'est pas accordé hors WhatsApp.

## 3. Propositions (sans inventer d'analyse)

1. Ajouter dans `_handle_turn` (avant l'extraction financière) une détection d'intention "proactive/suggestions/alertes/bilan complet" qui appelle `answer_whatsapp_proactive(db, business_id=..., locale=...)` et renvoie le texte formaté. Réutiliser les mots-clés existants (`_AI_INTENT`, `_DAY_SUMMARY`) + nouveaux marqueurs ("suggestions", "alertes", "que dois-je vérifier", "bilan complet").
2. Ajouter une commande déterministe "activer les alertes WhatsApp" / "désactiver les alertes WhatsApp" qui appelle `set_whatsapp_proactive_consent` et confirme l'état. Aucune écriture financière.
3. Exposer un endpoint/job (hors pipeline inbound, ex. cron quotidien) qui appelle `notify_whatsapp_proactive` pour les commerces ayant consenti, avec throttling et fenêtre de service client Meta (24h) respectée.
4. Conserver la règle : proactivité = alertes, jamais écriture. Confirmation explicite pour toute action proposée.

## 4. Contraintes à respecter

- Ne jamais inventer d'analyse/alerte : uniquement données backend existantes.
- Configurable, non intrusif, limité en fréquence (dédup par jour, consentement explicite).
- Pas de notification hors fenêtre de service Meta sans template approuvé.
- Aucun appel IA payant pour générer des suggestions ; le moteur est déterministe.
- Tests : vérifier que `collect_proactive_suggestions` ne crée rien en base (lecture seule) et que `notify_whatsapp_proactive` respecte le consentement.

## 5. Verdict proactivité

Le moteur existe et est de bonne qualité (data-grounded, basis explicite, consentement). Il n'est toutefois **pas branché** au canal conversationnel ni planifié. Maturité : **partielle** (moteur prêt, intégration manquante). À compléter pour atteindre la parité Web/WhatsApp sur la proactivité.
