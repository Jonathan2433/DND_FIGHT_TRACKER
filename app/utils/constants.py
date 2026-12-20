"""Constantes de l'application D&D Combat Tracker"""

# =====================
# TEMPLATES DE MONSTRES
# =====================

MONSTER_TEMPLATES = {
    "Gobelin": {
        "display_name": "Gobelin",
        "type": "Ennemi",
        "hp": 7,
        "ac": 15,
        "initiative": 2,
        "image": "monster_gobelin.svg"
    },
    "Hobgobelin": {
        "display_name": "Hobgobelin",
        "type": "Ennemi",
        "hp": 11,
        "ac": 18,
        "initiative": 1,
        "image": "monster_hobgobelin.svg"
    },
    "Ours-gobelin": {
        "display_name": "Ours-gobelin",
        "type": "Ennemi",
        "hp": 27,
        "ac": 16,
        "initiative": 2,
        "image": "GOBELOURS.png"
    },
    "Brute des Manteaux-Rouges": {
        "display_name": "Brute des Manteaux-Rouges",
        "type": "Ennemi",
        "hp": 11,
        "ac": 14,
        "initiative": 1,
        "image": "FER_ROUGE.png"
    },
    "Loup": {
        "display_name": "Loup",
        "type": "Ennemi",
        "hp": 11,
        "ac": 13,
        "initiative": 2,
        "image": "monster_loup.svg"
    },
    "Nothic": {
        "display_name": "Nothic",
        "type": "Boss",
        "hp": 45,
        "ac": 15,
        "initiative": 3,
        "image": "NOTHIC.png"
    },
    "Spectre": {
        "display_name": "Spectre",
        "type": "Ennemi",
        "hp": 22,
        "ac": 12,
        "initiative": 2,
        "image": "monster_spectre.svg"
    },
    "Cube gélatineux": {
        "display_name": "Cube gélatineux",
        "type": "Ennemi",
        "hp": 84,
        "ac": 6,
        "initiative": -4,
        "image": "monster_cube_gelatineux.svg"
    },
    "Veninmort (Jeune dragon vert)": {
        "display_name": "Veninmort (Jeune dragon vert)",
        "type": "Boss",
        "hp": 136,
        "ac": 18,
        "initiative": 1,
        "image": "monster_veninmort.svg"
    },
    "Squelette": {
        "display_name": "Squelette",
        "type": "Boss",
        "hp": 13,
        "ac": 13,
        "initiative": 1,
        "image": "squelette.png"
    }
}

# =====================
# CONDITIONS D&D 2024 (SRD 5.2.1)
# =====================

# Les 15 conditions officielles du SRD 5.2.1 (D&D 2024).
# « Concentration » n'est PAS une condition officielle : c'est un marqueur
# de suivi, conservé séparément dans CONCENTRATION_MARKER ci-dessous.
# Les combattants existants stockent leurs conditions dans
# Combatant.conditions (chaîne séparée par des virgules) : les anciennes
# valeurs — y compris « Concentration » — restent donc lisibles telles
# quelles, elles ne sont simplement plus proposées comme conditions.
CONDITIONS_LIST = [
    "Aveuglé",
    "Charmé",
    "Assourdi",
    "Effrayé",
    "Agrippé",
    "Incapacité",
    "Invisible",
    "Paralysé",
    "Pétrifié",
    "Empoisonné",
    "À terre",
    "Entravé",
    "Étourdi",
    "Inconscient",
    "Épuisement"
]

CONDITIONS_DESCRIPTIONS = {
    "Aveuglé": "Ne voit rien. Échoue automatiquement aux tests basés sur la vue. Attaques contre lui avec avantage ; ses attaques avec désavantage.",
    "Charmé": "Ne peut pas attaquer ou cibler le charmeur avec des effets nuisibles. Le charmeur a avantage aux tests sociaux contre lui.",
    "Assourdi": "N'entend rien. Échoue automatiquement aux tests basés sur l'ouïe.",
    "Effrayé": "Désavantage aux tests et attaques tant que la source est visible. Ne peut pas se rapprocher volontairement de la source.",
    "Agrippé": "Vitesse = 0. Fin si l'agrippeur est neutralisé ou éloigné.",
    "Incapacité": "Ne peut entreprendre ni action, ni action bonus, ni réaction.",
    "Invisible": "Impossible à voir sans magie ou sens spécial. Jets d'attaque contre lui avec désavantage ; ses jets d'attaque avec avantage.",
    "Paralysé": "Incapable d'agir. Échoue aux sauvegardes FOR/DEX. Attaques contre lui avec avantage. Coup critique automatique au contact.",
    "Pétrifié": "Transformé en pierre. Incapable d'agir. Résistance à tous les dégâts. Immunisé poison/maladie.",
    "Empoisonné": "Désavantage aux jets d'attaque et tests de caractéristique.",
    "À terre": "Désavantage aux attaques. Attaques contre lui avec avantage au corps à corps, désavantage à distance.",
    "Entravé": "Vitesse = 0. Désavantage aux attaques et sauvegardes DEX. Attaques contre lui avec avantage.",
    "Étourdi": "Incapable d'agir. Échoue aux sauvegardes FOR/DEX. Attaques contre lui avec avantage.",
    "Inconscient": "Incapable d'agir, tombe à terre. Échoue FOR/DEX. Attaques contre lui avec avantage. Critique auto au contact.",
    "Épuisement": "Applique des pénalités cumulatives selon le niveau d'épuisement."
}

# Marqueur de suivi (PAS une condition officielle) : avant la refonte,
# « Concentration » figurait dans CONDITIONS_LIST et pouvait donc être
# stockée dans Combatant.conditions. Aucun code ne la référençait
# nommément (vérifié par grep dans les templates combat, le service de
# combat et les routes) : elle n'était utilisée qu'en itérant
# CONDITIONS_LIST. La constante est conservée pour les usages de suivi
# actuels/futurs et pour documenter les anciennes données stockées.
CONCENTRATION_MARKER = "Concentration"
CONCENTRATION_DESCRIPTION = "Si vous subissez des dégâts, vous devez réussir un jet de sauvegarde de Constitution pour maintenir le sort."

# =====================
# TYPES DE COMBATTANTS
# =====================

COMBATANT_TYPES = [
    "PJ",
    "Ennemi",
    "Boss",
    "Neutre"
]

# =====================
# UPLOAD ET FICHIERS
# =====================

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "pdf"}

# =====================
# ACTIONS DE COMBAT
# =====================

COMBAT_ACTION_TYPES = [
    "damage",
    "heal",
    "condition",
    "ac_mod",
    "temp_hp",
    "status",
    "turn_time",
    "round_time"
]

# =====================
# DIFFICULTÉS DE RENCONTRES
# =====================

ENCOUNTER_DIFFICULTIES = [
    "Easy",
    "Medium",
    "Hard",
    "Deadly"
]
