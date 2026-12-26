# slskd-partage

Petite page web pour choisir, album par album, ce que l'on partage sur Soulseek avec [slskd](https://github.com/slskd/slskd).

- **Partagés** : les albums diffusés, avec un bouton pour les retirer.
- **Ma musique** : la bibliothèque, avec pochettes et bouton de partage.
- **Statistiques** : état du compte et du VPN, envois et réceptions, utilisateurs et dossiers les plus demandés.
- **Réglages** : dossiers source et de partage, hardlink ou copie, identifiants de la page.

Tri par artiste, album, date d'ajout, année, taille ou nombre de titres ; filtres par texte (sans tenir compte des accents), statut et format. La liste s'affiche par lots de 100 pour rester fluide avec une grosse collection. Un clic sur un artiste n'affiche que ses albums, un clic sur un album déplie ses titres.

Les albums qui semblent **incomplets** sont signalés et filtrables.

Thème clair, sombre ou automatique. Raccourcis : `/` pour rechercher, `Échap` pour effacer la recherche.

Le partage se fait par **hardlinks** (aucune place en plus) ou par **copie**, au choix. Retirer un album du partage ne touche jamais la bibliothèque. Un scan slskd est lancé après chaque changement.

Python seul, sans dépendance. Testé avec slskd 0.26.2.

## Prérequis

- Une bibliothèque rangée en `Artiste/Album/`.
- Un dossier de partage existant, séparé de la bibliothèque et déclaré dans slskd (`SLSKD_SHARED_DIR`).
- L'utilisateur `PUID:PGID` doit pouvoir lire la bibliothèque et écrire dans le partage. En mode hardlink, il doit aussi posséder les fichiers.

## Installation

```sh
cp .env.example .env   # puis le remplir
docker compose up -d
```

La page est servie sur le port 5031, avec les identifiants slskd. Le conteneur doit pouvoir joindre `SLSKD_URL` : ajouter au besoin le réseau Docker de slskd.

## Chemins et mode de partage

| | `hardlink` (défaut) | `copy` |
|---|---|---|
| Place utilisée | aucune en plus | le double |
| Disques différents | non | oui |
| Modifier les tags dans la bibliothèque | peut modifier aussi le partage | ne change pas le partage |

**Un dossier parent commun** : les deux modes sont possibles.

```sh
DATA_DIR=/srv/data
MUSIC_SUBDIR=music            # /srv/data/music
SHARE_SUBDIR=partage-soulseek # /srv/data/partage-soulseek
SHARE_MODE=hardlink           # ou copy
```

**Deux dossiers ou disques séparés** : copie uniquement, car Docker empêche les hardlinks entre deux montages, même sur le même disque. La bibliothèque est alors montée en lecture seule.

```sh
DATA_DIR=inutilise
COMPOSE_FILE=compose.yml:compose.copy.yml
MUSIC_DIR=/srv/musique
SHARE_DIR=/mnt/autre-disque/partage
```

Changer de mode n'affecte que les prochains albums partagés. Au démarrage, `docker logs slskd-partage` signale un dossier introuvable ou des hardlinks impossibles.

Sans Docker, `app/app.py` lit directement `MUSIC`, `SHARE`, `SHARE_MODE`, `SLSKD_URL`, `SLSKD_USER`, `SLSKD_PASS`, `ROOTS` et `CONFIG_DIR`.

## Bon à savoir

- **Date d'ajout** : date de dernière modification du dossier de l'album. Linux n'expose pas simplement la date de création à Python ; ajouter ou retirer un fichier de l'album la met donc à jour.
- **Année** : lue dans le nom du dossier, par exemple `Album (1977)`.
- **Albums incomplets** : déduits des trous dans la numérotation et du nombre de titres inscrit dans les tags (FLAC et MP3). C'est un indice, pas une certitude : des tags faux donnent un résultat faux.
- **Durées** : affichées pour les FLAC seulement.
- **Installation sur téléphone** : la page peut s'ajouter à l'écran d'accueil. Sur Android, l'installation en vraie application demande une adresse en HTTPS.
- La bibliothèque est gardée en mémoire 5 minutes. Le bouton **Chercher les nouveautés** la relit tout de suite et relance le scan slskd.

## Réglages depuis la page

Le `.env` donne les valeurs de départ. Les changements faits dans l'onglet **Réglages** sont enregistrés dans `config/config.json` et passent ensuite en priorité. Ce dossier doit appartenir à `PUID:PGID` : `sudo chown 1000:1000 config`.

- Seuls les dossiers montés dans le conteneur sont proposés (`ROOTS`, `/data` par défaut).
- Un nouveau dossier de partage doit être **vide**, car retirer un album y efface des fichiers.
- **slskd doit partager le même dossier** : changer le partage ici ne modifie pas la configuration de slskd.
- Le mot de passe de la page est enregistré sous forme d'empreinte. **Oublié ?** Supprimer `config/config.json` et redémarrer : les valeurs du `.env` reviennent.

## Relier un outil de rangement (facultatif)

Si un script range vos téléchargements (avec beets par exemple), **Chercher les nouveautés** peut le lancer. Monter un dossier commun et l'indiquer dans `SYNC_DIR` :

- la page y écrit `demande`, un nombre qui augmente à chaque clic ;
- le script y écrit `etat.json` :

```json
{"running": false, "request": 1700000000000, "sorted": ["Album"], "waiting": [{"name": "Autre", "why": "en cours"}], "error": null}
```

`request` reprend le nombre de la dernière demande traitée.

## Tests

```sh
python3 -m unittest discover tests
```

## Sécurité

L'authentification est en HTTP Basic, sans chiffrement, avec seulement une seconde d'attente après un échec. À garder sur le réseau local, ou derrière un proxy HTTPS.

## Droit d'auteur

Partager, c'est diffuser. N'ajoutez que de la musique que vous avez le droit de distribuer.
