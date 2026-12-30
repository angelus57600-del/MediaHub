<p align="center">
  <img src="logo.png" alt="MediaHub Logo" width="112" />
</p>

<h1 align="center">MediaHub</h1>

<p align="center">
  <strong>Tous vos médias. Un seul endroit.</strong><br/>
  Application native en Rust (Windows, macOS, Linux) — 100 % hors ligne, sobre et sécurisée.
</p>

---

## Aperçu de l'interface

| Écran de chargement | Interface principale |
| :---: | :---: |
| ![Écran de démarrage](assets/splash.png) | ![Interface MediaHub](assets/interface.png) |

---

## Fonctionnalités principales

- **Démarrage fluide** : écran de chargement centré avec le logo et animation discrète avant l'ouverture de la fenêtre principale.
- **Analyse en lecture seule** : parcourt vos disques et dossiers sans jamais déplacer, renommer ou supprimer de fichiers sans votre accord.
- **Classification contextuelle intelligente** :
  - **Logiciels & Jeux (Protégé)** : détecte les exécutables, bibliothèques et projets applicatifs (`.exe`, `.dll`, `.py`, `.js`, `Program Files`, `assets`, etc.) et **verrouille leur déplacement** pour ne jamais casser un logiciel.
  - **Littéraire / Romans** : détecte les documents littéraires (`.epub`, `.mobi`, `.docx`, `.odt`, `.pdf`, `.txt`, `.md` hors `README`/`LICENSE`) ainsi que les dossiers littéraires. **Toutes les images et sous-dossiers associés restent groupés avec le projet comme une unité complète.**
  - **Photos personnelles**, **Vidéos** et **Divers / Captures**.
- **Proposition de rangement (acceptée ou refusée)** : propose un classement par catégories avant visualisation ou organisation sur disque. Si vous cliquez sur **Refuser**, la proposition n'est plus redemandée automatiquement.
- **Déplacement sécurisé** : chaque fichier est copié, sa taille en octets est vérifiée avant suppression de l'original, les collisions sont renommées automatiquement (`nom (2).ext`), les projets littéraires restent groupés par dossier complet, et le dernier déplacement est annulable (`Menu ▾ → Annuler le dernier déplacement`).

---

## Détails techniques

- **Langage & UI** : Rust (`edition 2021`), `eframe` / `egui` (rendu natif GPU), `image`, `walkdir`, `rfd`, `serde` / `serde_json`.
- **Architecture** ([mediahub_rs](mediahub_rs)) :
  - `src/main.rs` : point d'entrée natif et icône de fenêtre embarquée.
  - `src/classifier.rs` : analyse contextuelle par dossier avec propagation descendante vers les sous-dossiers.
  - `src/scanner.rs` : parcours asynchrone multi-dossiers avec exclusion des répertoires système (`Windows`, `Program Files`, `AppData`, `/proc`, `/sys`, `Library`, etc.).
  - `src/ops.rs` : moteur de copie et de déplacement vérifié (`verified_move_file`), gestion des unités littéraires et ouverture native dans le système (`Explorer`, `Finder`, `xdg-open`).
  - `src/app.rs` : interface épurée, décodage asynchrone des vignettes sur pool de threads et visionneuse intégrée.
- **Stockage local** :
  - Windows : `%APPDATA%\MediaHub\`
  - macOS : `~/Library/Application Support/MediaHub/`
  - Linux : `~/.local/share/MediaHub/`

---

## Téléchargement et compilation multi-OS

- **Windows (64 bits)** : téléchargez directement [`MediaHub.exe`](MediaHub.exe) (binaire autonome sans dépendance externe).
- **Linux (x64)** : `MediaHub-Linux-x64.tar.gz`. Extraire puis lancer `./MediaHub/MediaHub`.
- **macOS** : `MediaHub-macOS-AppleSilicon.zip` (puces M1 et suivantes) ou `MediaHub-macOS-Intel.zip`. Extraire puis ouvrir `MediaHub.app`. L'application n'est pas signée par Apple : au premier lancement, autorisez-la dans *Réglages Système > Confidentialité et sécurité*.

Ces paquets sont fabriqués par GitHub Actions ([`build.yml`](.github/workflows/build.yml)). Ils sont disponibles dans l'onglet **Actions** (connexion GitHub requise) et joints aux [Releases](https://github.com/angelus57600-del/MediaHub/releases) à chaque nouvelle étiquette `v*`.

Pour compiler localement :

```bash
cd mediahub_rs
cargo build --release
```
