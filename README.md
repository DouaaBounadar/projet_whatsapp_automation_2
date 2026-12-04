# Automatisation WhatsApp, Google Sheets et Streamlit

Ce projet relie WhatsApp Cloud, Google Sheets et un tableau de bord Streamlit. Le backend peut traiter un dataset de messages multimédias avec un plafond mensuel configuré à 1 000 envois.

## Architecture

- **`backend_cloud_function/`** : backend destiné à Google Cloud Functions. `main.py` expose le point d'entrée HTTP ; `rules_engine.py` traite les messages à envoyer et le quota mensuel ; `whatsapp_api.py` gère les messages texte, liens, PDF, images et vidéos ainsi que les modèles Meta ; `sheets_api.py` gère Google Sheets.
- **`frontend_streamlit/`** : tableau de bord commercial Streamlit dans `app.py` ; `data_manager.py` centralise l'accès aux données et les métriques.
- **Google Sheets** : stockage et consultation des données partagées entre les composants.
- **`credentials/`** : modèles locaux pour les paramètres d'environnement et le compte de service Google. Ce dossier est ignoré par Git ; ne publiez jamais de vrais identifiants.

```text
projet_whatsapp_automation/
├── backend_cloud_function/
│   ├── main.py
│   ├── messages_templates.py
│   ├── rules_engine.py
│   ├── sheets_api.py
│   ├── config.py
│   ├── whatsapp_api.py
│   ├── simulate_crm.py
│   └── requirements.txt
├── frontend_streamlit/
│   ├── app.py
│   ├── data_manager.py
│   └── requirements.txt
├── credentials/
│   ├── .env
│   └── google_service_account.json
├── .gitignore
└── README.md
```

## Prérequis

- Python 3.10 ou plus récent
- Un compte Google Cloud avec l'API Google Sheets activée et un compte de service
- Un projet WhatsApp Business Platform configuré dans Meta
- Un Google Sheet auquel le compte de service a accès

## Dataset et envoi

Le Google Sheet doit contenir au minimum les colonnes `Telephone`, `Statut`, `Message` et `Date_Envoi`. La colonne `Type_Message` est facultative ; si elle est absente ou vide, le message est envoyé comme texte. Les types acceptés sont `texte`, `link`/`lien`/`url`, `pdf`, `image` et `video` (la casse est ignorée). Les liens web sont envoyés comme messages texte avec aperçu d'URL. Pour `pdf`, `image` et `video`, `Message` contient une URL HTTP(S) ou un chemin de fichier accessible au backend ; le fichier est transféré à Meta via `/media`, puis envoyé avec son `media_id`.

Le backend traite uniquement les lignes dont `Statut` vaut `À_Envoyer`. Les contenus vides sont ignorés. Après un envoi accepté par Meta, la ligne passe à `Déjà_Envoyé` et reçoit une `Date_Envoi` au format `%d/%m/%Y %H:%M`. Le quota compte ces lignes pour le mois et l'année en cours et limite le traitement à 1 000 messages. Une date invalide sur une ligne déjà envoyée bloque prudemment les nouveaux envois, car le quota ne peut pas être vérifié de façon fiable.

`main.py` traite un lot par appel HTTP ; le déploiement doit donc être déclenché périodiquement (par exemple avec Cloud Scheduler) pour traiter les nouvelles lignes.

## Configuration des identifiants

1. Copiez les valeurs fournies par Meta dans `credentials/.env` : jeton d'API et identifiant du numéro de téléphone. Adaptez également `WHATSAPP_API_VERSION` si nécessaire.
2. Remplacez les champs `A_REMPLIR` de `credentials/google_service_account.json` par les valeurs du fichier JSON du compte de service Google. Conservez un JSON valide et gardez ce fichier privé.
3. Renseignez `GOOGLE_SHEET_ID` avec l'identifiant du document Google Sheets et vérifiez `GOOGLE_CREDENTIALS_PATH` depuis le répertoire du composant qui l'utilisera.
4. Partagez le Google Sheet avec l'adresse e-mail du compte de service, avec les permissions nécessaires.

Les fichiers et le dossier `credentials/` sont exclus du contrôle de version. Les valeurs d'exemple ne sont pas des identifiants valides et doivent être remplacées avant toute exécution.

## Installation locale

Depuis la racine du projet :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend_cloud_function\requirements.txt -r frontend_streamlit\requirements.txt
```

Cette installation prépare les dépendances des deux composants. Le backend et le tableau de bord peuvent être lancés avec les commandes ci-dessous.

## Tester la connexion Google Sheets

Après avoir remplacé les valeurs factices dans `credentials/.env` et renseigné le JSON du compte de service, partagez le document Sheets avec l'adresse e-mail de ce compte. Depuis la racine du projet, lancez :

```powershell
.\.venv\Scripts\python.exe .\backend_cloud_function\sheets_api.py
```

Le test vérifie les en-têtes attendus et affiche le nombre de clients ainsi que les trois premières lignes, sans modifier le document. Le chemin des identifiants est résolu relativement au dossier du backend, quel que soit le répertoire courant du terminal.

## Tester l'API WhatsApp

Renseignez `WHATSAPP_API_TOKEN` et `WHATSAPP_PHONE_NUMBER_ID` dans `credentials/.env`, puis remplacez `TEST_PHONE` dans `backend_cloud_function/whatsapp_api.py` par un numéro de test au format international. Depuis la racine du projet, lancez :

```powershell
.\.venv\Scripts\python.exe .\backend_cloud_function\whatsapp_api.py
```

Cette commande envoie le modèle de test `hello_world` en anglais au numéro configuré. Elle n'envoie rien tant que le jeton ou le numéro de test conserve sa valeur factice. Les fonctions d'envoi peuvent également être appelées directement depuis le backend.

## Lancer le tableau de bord Streamlit

Depuis la racine du projet, lancez :

```powershell
streamlit run frontend_streamlit/app.py
```

Le tableau de bord propose un espace de démonstration pour envoyer la file, réinitialiser le dataset ou démarrer/arrêter une simulation CRM live (un cycle toutes les 5 secondes, limitée à 30 cycles). Chaque cycle traite immédiatement la ligne simulée. Le formulaire ajoute le média ou lien dans `Message`, le texte personnalisé dans `Contexte`, et permet d'envoyer uniquement cette nouvelle ligne immédiatement. Il affiche également les messages à envoyer et déjà envoyés, les lignes vides ignorées, le quota du mois et la base filtrable.

## Déployer sur Streamlit Community Cloud

1. Publiez le dépôt sur GitHub et créez une application sur [share.streamlit.io](https://share.streamlit.io).
2. Sélectionnez le dépôt, la branche et le fichier principal `frontend_streamlit/app.py`. Streamlit Cloud installera les dépendances depuis le `requirements.txt` à la racine.
3. Dans les paramètres **Secrets** de l'application, ajoutez les clés suivantes :

```toml
GOOGLE_SHEET_ID = "identifiant-du-google-sheet"
WHATSAPP_API_TOKEN = "jeton-meta"
WHATSAPP_PHONE_NUMBER_ID = "identifiant-du-numero-meta"

[gcp_service_account]
type = "service_account"
project_id = "..."
private_key_id = "..."
private_key = "..."
client_email = "..."
client_id = "..."
token_uri = "https://oauth2.googleapis.com/token"
```

Le compte de service doit avoir accès au Google Sheet. Gardez ces secrets dans les paramètres Streamlit, jamais dans Git. En local, les valeurs de `credentials/.env` et le fichier JSON Google restent utilisables. Les liens de démonstration Drive doivent être accessibles au compte qui télécharge les médias.

Pour la simulation CRM, configurez éventuellement `DEMO_PHONE_1` et `DEMO_PHONE_2` dans les secrets Streamlit ou dans `credentials/.env`. Si ces valeurs sont absentes, la simulation réutilise les premiers numéros distincts et valides déjà présents dans la feuille.

## Simuler des lignes de test

Depuis la racine du projet, réinitialisez d'abord la feuille de démonstration puis, si souhaité, lancez l'ajout périodique de lignes multimédias :

```powershell
.\.venv\Scripts\python.exe .\backend_cloud_function\simulate_crm.py --reset
.\.venv\Scripts\python.exe .\backend_cloud_function\simulate_crm.py --interval 45
```

`--reset` efface le contenu actuel de la feuille et ajoute une première ligne utilisant le premier média Google Drive. Les cycles tournent sur les sept médias Drive de démonstration (`video`, `image`, `document`) et deux catalogues web (`link`). Utilisez uniquement une feuille dédiée à la démonstration.
