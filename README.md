# Bataille P2P (Python)

Version Python du jeu **La Bataille** en LAN, avec découverte locale par broadcast UDP.

## Lancer

Dans deux terminaux sur le même sous-réseau :

- Joueur 1
  - `python3 main.py --name Alice --port 0`
- Joueur 2
  - `python3 main.py --name Bob --port 0`

Le pairing est automatique. Si besoin, relance les deux instances en même temps.

## Notes

- La synchro de tour/étape empêche les décalages.
- Le deck est distribué par un seul joueur (host) et la partie reste cohérente.
- En cas de blocage, ferme les deux instances et relance.
