# slskd-partage

Petite page web pour choisir, album par album, ce que l'on partage sur Soulseek avec [slskd](https://github.com/slskd/slskd).

- **Partagés** : les albums diffusés, avec un bouton pour les retirer.
- **Ma musique** : la bibliothèque, avec pochettes, filtre et bouton de partage.
- **Statistiques** : état du compte et du VPN, envois et réceptions, utilisateurs et dossiers les plus demandés.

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

Sans Docker, `app/app.py` lit directement `MUSIC`, `SHARE`, `SHARE_MODE`, `SLSKD_URL`, `SLSKD_USER` et `SLSKD_PASS`.

## Tests

```sh
python3 -m unittest discover tests
```

## Sécurité

L'authentification est en HTTP Basic, sans chiffrement ni limite de tentatives. À garder sur le réseau local, ou derrière un proxy HTTPS.

## Droit d'auteur

Partager, c'est diffuser. N'ajoutez que de la musique que vous avez le droit de distribuer.
