# SISTA GCS — station sol UGV/UAV (IndoorNav / OutdoorNav)

Application de bureau multiplateforme (Windows + Ubuntu), construite avec
PySide6 (Qt) et roslibpy. Elle fournit :

- un **simulateur complet** de toutes les fonctions (carte SLAM indoor,
  carte GPS outdoor, telemetrie, mission, PTZ) qui exerce exactement le
  meme code que le pilotage reel ;
- un **controle temps reel** du robot via `rosbridge_suite` (ROS2) +
  `roslibpy`, sans necessiter d'installation ROS2 sur le poste de pilotage ;
- une **cartographie reelle** : carte SLAM indoor (grille d'occupation
  `nav_msgs/OccupancyGrid`) et carte GPS outdoor a tuiles OpenStreetMap
  (Leaflet, embarque localement — fonctionne sans acces internet, seules
  les tuiles elles-memes necessitent une connexion) ;
- des flux camera MJPEG (Tapo C210 PTZ, RealSense avant, Kinect arriere) ;
- un paquet installable sur chaque plateforme (voir ci-dessous).

## Lancer en developpement

```bash
pip install -r requirements.txt
python3 main.py
```

## Construire les installeurs

### Ubuntu / Debian (.deb)

```bash
pip install -r requirements.txt pyinstaller
pyinstaller pyinstaller/sista_gcs.spec --noconfirm
bash packaging/linux/build_deb.sh 0.1.0
```

Produit `packaging/linux/sista-gcs_0.1.0_amd64.deb`, installable par
`sudo apt install ./sista-gcs_0.1.0_amd64.deb`, puis lancable par la
commande `sista-gcs` ou depuis le menu des applications.

**Important** : construisez ce paquet directement sur une machine Ubuntu de
la meme version que les postes cibles (ou dans un conteneur/CI dedie) — un
exécutable PyInstaller lie des bibliotheques systeme (glibc, Qt, X11) de la
machine de build et n'est pas garanti portable d'une version d'Ubuntu a une
autre. Ce depot a ete construit et teste (demarrage verifie en conditions
headless) dans l'environnement de developpement ; refaites la construction
sur votre propre Ubuntu cible avant diffusion.

### Windows (.exe)

Le poste de developpement ne pouvant ni compiler ni executer un binaire
Windows, la construction se fait automatiquement par le pipeline CI GitHub
Actions `.github/workflows/build-windows.yml` (runner `windows-latest`) :

- declenchement automatique sur un tag `vX.Y.Z` (publie aussi une release
  GitHub avec l'installeur joint) ;
- declenchement manuel possible depuis l'onglet Actions ("Run workflow") ;
- construit l'executable fige (PyInstaller), verifie par un test de fumee
  qu'il demarre reellement sans planter, puis construit l'installeur
  `SISTA_GCS_Setup_<version>.exe` avec Inno Setup (`windows/sista_gcs.iss`).

Recuperez l'installeur dans les artefacts du workflow (ou la release, si
declenche par tag).

## Architecture du code

- `app/data_source.py` : interface commune `DataSource` (simulateur et
  connexion reelle implementent exactement la meme interface, donc l'IHM ne
  sait jamais laquelle est active).
- `app/simulator.py` : simulateur hors-ligne complet.
- `app/ros_client.py` : connexion reelle (rosbridge/roslibpy). La connexion
  se fait dans un thread dedie pour ne jamais geler l'IHM, et un echec de
  connexion est journalise proprement plutot que de faire planter l'appli.
- `app/widgets/` : composants Qt de l'IHM (carte indoor, carte GPS outdoor,
  cameras, PTZ, mission, telemetrie, barres sup/inf).
- `app/data_model.py` : modele de donnees partage (signaux Qt), seul point
  de verite entre la source de donnees et l'IHM.

## Cote robot : noeuds ROS2 a ajouter

Deux noeuds, livres dans `ugv_drive` (package ROS2 deja existant du
projet), sont necessaires pour que les commandes envoyees par cette
application produisent un effet reel sur le robot :

- `mission_relay_node` : relaie `/mission/waypoints` et `/mission/control`
  (recus de la GCS) vers l'action Nav2 standard `FollowWaypoints`, et publie
  `/mission/feedback` (JSON : etat, progression, index courant) en retour.
- `tapo_ptz_bridge_node` : relaie `/tapo_c210/ptz_cmd` ([pan, tilt, zoom])
  vers la camera Tapo C210 via `pytapo` (API locale, sans compte cloud).

Ces deux noeuds documentent explicitement, en commentaire, leurs
hypotheses et limites materielles connues (ex. la C210 n'a pas de zoom
optique motorise ; la fonction d'accostage reel n'est pas encore cablee,
faute de specification — a completer).

## Limitations connues / points ouverts

- La classification du fix GPS (SPP/SBAS/RTK) dans `ros_client.py` est une
  approximation a partir de `NavSatStatus.status` ; a affiner avec
  `/mavros/gpsstatus/gps1/raw` pour distinguer RTK Float/Fixed sur le
  Pixhawk reel.
- `rosbridge_suite` n'implemente pas d'authentification par defaut — point
  deja signale dans le document ICD comme ecart de securite a traiter
  (IEC 62443) avant tout deploiement hors reseau de confiance.
- La fonction d'accostage (dock/undock) n'a pas encore de sous-systeme
  materiel specifie : `mission_relay_node._dock()` journalise la demande
  sans effet, en attendant cette specification.
