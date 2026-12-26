# slskd-partage

Petite page web pour choisir, album par album, ce que l'on partage sur Soulseek avec [slskd](https://github.com/slskd/slskd).

- **Partagés** : les albums diffusés, avec un bouton pour les retirer.
- **Ma musique** : la bibliothèque, avec pochettes, filtre et bouton de partage.
- **Statistiques** : état du compte et du VPN, envois et réceptions, utilisateurs et dossiers les plus demandés.

Le partage se fait par **hardlinks** : aucune place en plus, et retirer un album du partage ne touche jamais la bibliothèque. Un scan slskd est lancé après chaque changement.

Python seul, sans dépendance. Testé avec slskd 0.26.2.

## Prérequis

- Une bibliothèque rangée en `music/Artiste/Album/`.
- Un dossier `partage-soulseek` existant, sur le **même système de fichiers**, déclaré dans slskd (`SLSKD_SHARED_DIR`).
- L'utilisateur du conteneur (`1000:1000` par défaut) doit pouvoir écrire dans le dossier partagé et posséder les fichiers de la bibliothèque.

## Installation

```sh
cp .env.example .env   # puis le remplir
docker compose up -d
```

La page est servie sur le port 5031, avec les identifiants slskd. Le conteneur doit pouvoir joindre `SLSKD_URL` : ajouter au besoin le réseau Docker de slskd.

| Variable | Rôle | Défaut |
|---|---|---|
| `SLSKD_URL`, `SLSKD_USER`, `SLSKD_PASS` | accès à slskd, et connexion à la page | obligatoires |
| `MUSIC` | bibliothèque, vue du conteneur | `/data/music` |
| `SHARE` | dossier partagé, vu du conteneur | `/data/partage-soulseek` |

## Sécurité

L'authentification est en HTTP Basic, sans chiffrement ni limite de tentatives. À garder sur le réseau local, ou derrière un proxy HTTPS.

## Droit d'auteur

Partager, c'est diffuser. N'ajoutez que de la musique que vous avez le droit de distribuer.
