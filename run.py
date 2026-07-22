"""Script de lancement rapide de Friday V2.

Lance depuis la racine du projet (dossier parent de src/).
Ne modifie pas sys.path - utilise les imports absolus.
"""

import sys
from pathlib import Path

# Vérifier Python 3.12+
if sys.version_info < (3, 12):
    print("❌ Friday V2 nécessite Python 3.12 ou supérieur")
    sys.exit(1)

# Vérifier qu'on lance depuis le bon dossier
if not Path("src").exists():
    print("❌ Erreur: Le dossier 'src/' n'est pas trouvé.")
    print("   Assure-toi de lancer ce script depuis la racine du projet Friday V2.")
    print(f"   Dossier actuel: {Path.cwd()}")
    sys.exit(1)

# Lancer le main
from main import main

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n👋 Arrêt demandé par l'utilisateur")
    except Exception as e:
        print(f"\n💥 Erreur fatale: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
