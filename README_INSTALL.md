# Friday V2 - Guide d'Installation

## Prérequis

- Windows 10/11
- Python 3.12+
- Microphone (pour le vocal)
- Clé API OpenRouter (gratuit avec crédits)

## Installation

### 1. Cloner / Extraire le projet

```bash
cd friday_v2
```

### 2. Créer l'environnement virtuel

```bash
python -m venv venv
venv\Scripts\activate
```

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 4. Installer Tesseract-OCR (pour l'OCR)

1. Télécharger: https://github.com/UB-Mannheim/tesseract/wiki
2. Installer avec les langues **fra** et **eng**
3. Ajouter au PATH: `C:\Program Files\Tesseract-OCR`

### 5. Configurer l'API

```bash
copy .env.example .env
```

Éditer `.env`:
```
FRIDAY_LLM_API_KEY=sk-or-v1-VOTRE-CLE-OPENROUTER
```

Obtenir une clé: https://openrouter.ai/keys

### 6. Lancer Friday

```bash
python run.py
```

Ou directement:
```bash
python main_v2.py
```

## Utilisation

### Mode Texte
1. Écrire dans le champ en bas
2. Appuyer sur Entrée ou cliquer "Envoyer"

### Mode Vocal
1. Cliquer sur "🎤 Voix" (push-to-talk)
2. Parler clairement
3. Friday exécute et répond vocalement

### Mode Vocal Continu (main_v2.py)
- Friday écoute en permanence en arrière-plan
- Dit "Friday" ou attend le silence
- Parler naturellement

## Plugins

Créer un plugin:
1. Créer un dossier dans `plugins/mon_plugin/`
2. Créer `__init__.py` avec une classe héritant de `FridayPlugin`
3. Relancer Friday - le plugin se charge automatiquement

Voir `plugins/example/` pour un exemple complet.

## Tests

```bash
pytest
```

## Architecture

```
Utilisateur -> Conversation -> Goal -> Plan -> Execution
                    ↓
            Vision <- Tools <- Security <- Validation
```

## Support

- Logs: `logs/friday.log`
- Base de données: `data/friday.db`
- Prompts: `prompts/*.md`
