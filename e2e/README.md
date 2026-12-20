# Recette Playwright — Whatzabi Shop

Suite de tests de bout en bout de la PWA commerçant (`/auth/app`), exécutée sur un
téléphone Android simulé (Pixel 5, fuseau Africa/Porto-Novo, langue fr-FR).

## Lancer la recette en local (recommandé)

Le script crée une base **neuve et indépendante** (`whatzabi_recette_<horodatage>`),
l'initialise avec `app.db.recette`, ajoute une boutique de test, démarre l'API et
lance les tests :

```bash
PGURL_ADMIN=postgresql://postgres@localhost:5432/postgres ./e2e/scripts/recette-locale.sh
# un seul fichier :  ./e2e/scripts/recette-locale.sh tests/05-vente-express.spec.ts
```

Rapport HTML : `e2e/rapport-recette/index.html` (captures, vidéos et traces des échecs).

Comptes créés par `e2e/scripts/seed_recette.py` (mot de passe `Recette2026!`) :

| Rôle | Numéro |
| --- | --- |
| Propriétaire (OWNER) | 22990000001 |
| Vendeur (SELLER) | 22990000002 |

## Lancer contre un autre environnement

```bash
cd e2e && npm ci
RECETTE_BASE_URL=https://<instance-de-recette> \
RECETTE_OWNER_PHONE=... RECETTE_SELLER_PHONE=... RECETTE_PASSWORD=... \
npx playwright test
```

⚠️ Jamais contre la base pilote : la suite crée des produits, ventes, achats, dépenses
et annule des ventes. Utiliser une instance de recette dédiée.

## Contenu

| Fichier | Parcours |
| --- | --- |
| 01-connexion | Connexion, erreurs, session, déconnexion, rôle vendeur |
| 02-navigation | Onglets, menu Plus, actions rapides, absence d'erreurs 5xx |
| 03-catalogue | Création, doublon, validations, modification, réapprovisionnement |
| 04-clients-fournisseurs | Création client / fournisseur, validations |
| 05-vente-express | Caisse : comptant, rendu monnaie, stock, rupture, crédit, partiel, brouillon |
| 06-achats-depenses | Achat fournisseur (stock), dépenses |
| 07-annulation-encaissement | Annulation avec motif, encaissement de créance |
| 08-droits-securite | Droits du vendeur, API sans jeton, routes admin, PWA |
| 09-affichage-coherence | Heures locales, libellés, reçu, chiffre d'affaires |
| 10-hors-ligne | Vente sans réseau puis synchronisation sans doublon |

Les tests dont le message commence par `ANOMALIE :` décrivent un défaut constaté :
ils échouent tant que le défaut n'est pas corrigé.
