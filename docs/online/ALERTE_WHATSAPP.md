# Alerte WhatsApp au commerçant

Code : `app/domains/online/internal/whatsapp_alert.py`. Éteinte tant que les variables ci-dessous ne sont pas toutes posées.

Modèle à créer dans WhatsApp Manager : catégorie **Utilitaire**, langue **Français (fr)**, nom `nouvelle_commande`.

> Nouvelle commande {{1}} sur votre boutique {{2}}. Montant : {{3}}, {{4}}. Ouvrez votre espace Whatzabi pour la confirmer.

Exemples à fournir : `WO-1234567890`, `Chez Awa`, `4 500 FCFA`, `livraison`.

Mise en route, sur le service Online, seulement après l'accord sur le coût :
`WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ALERT_TEMPLATE=nouvelle_commande`, `WHATSAPP_ALERTS_ENABLED=true`.
Plafond : `WHATSAPP_ALERTS_DAILY_MAX` (100 messages par boutique et par jour).

Le commerçant active ensuite lui-même les messages dans « Paramètres ». Pour tout arrêter : `WHATSAPP_ALERTS_ENABLED=false`.
Les journaux disent si Meta a accepté le message ; ils ne disent pas s'il est arrivé (il faudrait lire les statuts reçus par le robot).
