# -*- coding: utf-8 -*-
"""Moteur de règles D&D 2024 (référentiel strict, lot 2 de la refonte).

Fonctions pures, sans aucune dépendance à Flask : les entrées sont les choix
du joueur, la sortie est une fiche calculée accompagnée de la trace des
règles appliquées (chaînes en français).

Les données proviennent des fichiers versionnés et tracés de
``app/data/dnd2024/`` (chaque entrée porte sa ``source`` : ``srd_5.2.1``
ou ``phb_2024``). Chargement paresseux avec cache au niveau du module.
"""

import json
import math
from pathlib import Path

# Codes courts des six caractéristiques, dans l'ordre canonique.
ABILITIES = ["for", "dex", "con", "int", "sag", "cha"]

ABILITY_LABELS_FR = {
    "for": "Force",
    "dex": "Dextérité",
    "con": "Constitution",
    "int": "Intelligence",
    "sag": "Sagesse",
    "cha": "Charisme",
}

# Compétence (nom FR) -> code de la caractéristique liée.
SKILL_ABILITY = {
    "Acrobaties": "dex",
    "Dressage": "sag",
    "Arcanes": "int",
    "Athlétisme": "for",
    "Tromperie": "cha",
    "Histoire": "int",
    "Perspicacité": "sag",
    "Intimidation": "cha",
    "Investigation": "int",
    "Médecine": "sag",
    "Nature": "int",
    "Perception": "sag",
    "Représentation": "cha",
    "Persuasion": "cha",
    "Religion": "int",
    "Escamotage": "dex",
    "Discrétion": "dex",
    "Survie": "sag",
}

ALL_SKILLS = list(SKILL_ABILITY.keys())

# ---------------------------------------------------------------------------
# Chargement des données (paresseux + cache module)
# ---------------------------------------------------------------------------

_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "dnd2024"
_CACHE = {}


def _load(name):
    """Charge (une seule fois) un fichier JSON de ``app/data/dnd2024/``."""
    if name not in _CACHE:
        with open(_DATA_DIR / name, encoding="utf-8") as handle:
            _CACHE[name] = json.load(handle)
    return _CACHE[name]


def load_classes():
    """Retourne le dictionnaire {id: entrée} des 12 classes 2024."""
    return {entry["id"]: entry for entry in _load("classes.json")}


def load_backgrounds():
    """Retourne le dictionnaire {id: entrée} des 16 historiques 2024."""
    return {entry["id"]: entry for entry in _load("backgrounds.json")}


def load_species():
    """Retourne le dictionnaire {id: entrée} des 10 espèces 2024."""
    return {entry["id"]: entry for entry in _load("species.json")}


def load_subclasses():
    """Retourne la liste des 48 sous-classes (choix au niveau 3)."""
    return _load("subclasses.json")


def load_languages():
    """Retourne la liste des langues (le Commun est imposé)."""
    return _load("languages.json")


def load_origin_feats():
    """Retourne le dictionnaire {id: entrée} des dons d'origine."""
    return {entry["id"]: entry for entry in _load("origin_feats.json")}


def get_class(class_id):
    """Retourne l'entrée de classe ou lève ValueError (message FR)."""
    classes = load_classes()
    if class_id not in classes:
        raise ValueError(f"Classe inconnue : {class_id!r}.")
    return classes[class_id]


def get_background(background_id):
    """Retourne l'entrée d'historique (dict ou id) ou lève ValueError."""
    if isinstance(background_id, dict):
        return background_id
    backgrounds = load_backgrounds()
    if background_id not in backgrounds:
        raise ValueError(f"Historique inconnu : {background_id!r}.")
    return backgrounds[background_id]


def get_species(species_id):
    """Retourne l'entrée d'espèce ou lève ValueError (message FR)."""
    species = load_species()
    if species_id not in species:
        raise ValueError(f"Espèce inconnue : {species_id!r}.")
    return species[species_id]


# ---------------------------------------------------------------------------
# Calculs de base
# ---------------------------------------------------------------------------

def ability_modifier(value):
    """Modificateur de caractéristique : plancher((valeur - 10) / 2)."""
    return math.floor((int(value) - 10) / 2)


def proficiency_bonus(level):
    """Bonus de maîtrise selon le niveau (1-4 : +2, ..., 17-20 : +6)."""
    level = int(level)
    if not 1 <= level <= 20:
        raise ValueError("Le niveau doit être compris entre 1 et 20.")
    return 2 + (level - 1) // 4


# ---------------------------------------------------------------------------
# Méthodes de génération des caractéristiques
# ---------------------------------------------------------------------------

POINT_BUY_COSTS = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27
STANDARD_ARRAY = [15, 14, 13, 12, 10, 8]


def _check_scores_dict(scores, context):
    """Vérifie qu'un dict de scores couvre exactement les 6 caractéristiques."""
    if not isinstance(scores, dict) or set(scores.keys()) != set(ABILITIES):
        raise ValueError(
            f"{context} : il faut exactement les 6 caractéristiques "
            f"({', '.join(ABILITIES)})."
        )


def point_buy_total(scores):
    """Coût total en points d'achat d'un ensemble de scores (base 8-15)."""
    _check_scores_dict(scores, "Achat par points")
    total = 0
    for code, value in scores.items():
        value = int(value)
        if value not in POINT_BUY_COSTS:
            raise ValueError(
                f"Achat par points : la valeur {value} pour "
                f"{ABILITY_LABELS_FR[code]} est hors de la plage 8-15."
            )
        total += POINT_BUY_COSTS[value]
    return total


def validate_point_buy(scores, budget=POINT_BUY_BUDGET):
    """Valide un achat par points : plage 8-15 et total <= 27 points."""
    total = point_buy_total(scores)
    if total > budget:
        raise ValueError(
            f"Achat par points : total de {total} points, supérieur au "
            f"budget de {budget} points."
        )
    return True


def validate_standard_array(scores):
    """Valide le tableau standard : le multi-ensemble {15,14,13,12,10,8}."""
    _check_scores_dict(scores, "Tableau standard")
    values = sorted(int(v) for v in scores.values())
    if values != sorted(STANDARD_ARRAY):
        raise ValueError(
            "Tableau standard : les valeurs doivent être exactement "
            "15, 14, 13, 12, 10 et 8, chacune utilisée une seule fois."
        )
    return True


def roll_4d6_drop_lowest(rng):
    """Lance 4d6, écarte le plus faible et retourne la somme des 3 autres."""
    rolls = sorted(rng.randint(1, 6) for _ in range(4))
    return sum(rolls[1:])


def generate_ability_rolls(rng):
    """Génère les 6 jets de caractéristiques (4d6, garder les 3 meilleurs)."""
    return [roll_4d6_drop_lowest(rng) for _ in range(6)]


# ---------------------------------------------------------------------------
# Augmentations d'historique
# ---------------------------------------------------------------------------

def apply_background_increases(base_scores, background, allocation):
    """Applique les augmentations d'historique à des scores de base.

    ``background`` : entrée d'historique (dict) ou son identifiant.
    ``allocation`` :
      - ``{"mode": "2_1", "plus2": code, "plus1": code}``
      - ``{"mode": "1_1_1", "abilities": [code, code, code]}``

    Seules les 3 caractéristiques listées par l'historique sont admises,
    et aucun score final ne peut dépasser 20. Lève ValueError (message FR)
    en cas d'allocation invalide ; retourne un nouveau dict de scores.
    """
    _check_scores_dict(base_scores, "Scores de base")
    entry = get_background(background)
    allowed = list(entry["caracteristiques"])
    if not isinstance(allocation, dict) or "mode" not in allocation:
        raise ValueError("Augmentations d'historique : mode manquant.")

    increases = {}
    mode = allocation["mode"]
    if mode == "2_1":
        plus2 = allocation.get("plus2")
        plus1 = allocation.get("plus1")
        if not plus2 or not plus1:
            raise ValueError(
                "Mode +2/+1 : il faut désigner la caractéristique à +2 "
                "et celle à +1."
            )
        if plus2 == plus1:
            raise ValueError(
                "Mode +2/+1 : les deux augmentations doivent porter sur "
                "deux caractéristiques différentes."
            )
        increases = {plus2: 2, plus1: 1}
    elif mode == "1_1_1":
        abilities = allocation.get("abilities")
        if abilities is None:
            # Forme abrégée : +1 aux trois caractéristiques de l'historique.
            abilities = allowed
        if sorted(abilities) != sorted(allowed):
            raise ValueError(
                "Mode +1/+1/+1 : les trois augmentations doivent porter "
                "exactement sur les 3 caractéristiques de l'historique "
                f"({', '.join(ABILITY_LABELS_FR[c] for c in allowed)})."
            )
        increases = {code: 1 for code in allowed}
    else:
        raise ValueError(
            f"Mode d'augmentation inconnu : {mode!r} "
            "(attendu : « 2_1 » ou « 1_1_1 »)."
        )

    for code in increases:
        if code not in allowed:
            raise ValueError(
                f"Augmentation refusée : {ABILITY_LABELS_FR.get(code, code)} "
                "ne fait pas partie des caractéristiques de l'historique "
                f"({', '.join(ABILITY_LABELS_FR[c] for c in allowed)})."
            )

    final = {}
    for code in ABILITIES:
        value = int(base_scores[code]) + increases.get(code, 0)
        if value > 20:
            raise ValueError(
                f"Plafond dépassé : {ABILITY_LABELS_FR[code]} atteindrait "
                f"{value}, au-delà du maximum de 20."
            )
        final[code] = value
    return final


# ---------------------------------------------------------------------------
# Fiche calculée
# ---------------------------------------------------------------------------

def _lineage_option(species_entry, lineage):
    """Retourne l'option de lignée choisie (dict) ou None."""
    if not lineage or not species_entry.get("lignee"):
        return None
    for option in species_entry["lignee"]["options"]:
        if isinstance(option, dict) and option.get("nom") == lineage:
            return option
        if isinstance(option, str) and option == lineage:
            return {"nom": option}
    return None


def compute_sheet(class_id, species_id, background_id, final_scores,
                  skill_choices, level=1, bonus_skill=None, lineage=None):
    """Calcule la fiche complète d'un personnage de niveau ``level``.

    Paramètres :
      - ``class_id``, ``species_id``, ``background_id`` : identifiants des
        données tracées de ``app/data/dnd2024/`` ;
      - ``final_scores`` : dict {code: valeur} APRÈS augmentations
        d'historique ;
      - ``skill_choices`` : compétences choisies dans la liste de classe
        (nombre exact imposé par les données de classe) ;
      - ``bonus_skill`` : compétence supplémentaire (Humain « Compétent »),
        obligatoire seulement si l'espèce l'accorde et qu'on veut l'utiliser.

    Retourne un dict : modificateurs, bonus de maîtrise, PV max, dés de vie,
    CA sans armure, sauvegardes, compétences (les 18), initiative,
    perception passive, incantation (ou None), maîtrises d'armes restantes,
    et ``trace`` : la liste des explications FR de chaque calcul.
    Lève ValueError (message FR) si un choix est invalide.
    """
    _check_scores_dict(final_scores, "Scores finaux")
    level = int(level)
    bonus = proficiency_bonus(level)
    class_entry = get_class(class_id)
    species_entry = get_species(species_id)
    background_entry = get_background(background_id)
    trace = []

    scores = {code: int(final_scores[code]) for code in ABILITIES}
    modifiers = {code: ability_modifier(scores[code]) for code in ABILITIES}
    for code in ABILITIES:
        trace.append(
            f"{ABILITY_LABELS_FR[code]} {scores[code]} : modificateur "
            f"{modifiers[code]:+d} (plancher(({scores[code]} - 10) / 2))."
        )
    trace.append(f"Bonus de maîtrise au niveau {level} : +{bonus}.")

    # --- Compétences de classe : choix validés (nombre exact, liste) ---
    class_skills = class_entry["competences"]
    expected = class_skills["nombre"]
    choices = list(skill_choices or [])
    if len(choices) != expected:
        raise ValueError(
            f"Compétences de classe : {expected} choix exactement pour "
            f"{class_entry['nom_fr']} (reçu : {len(choices)})."
        )
    if len(set(choices)) != len(choices):
        raise ValueError("Compétences de classe : doublon dans les choix.")
    for name in choices:
        if name not in class_skills["liste"]:
            raise ValueError(
                f"Compétence « {name} » absente de la liste de classe de "
                f"{class_entry['nom_fr']}."
            )
    trace.append(
        f"Compétences de classe choisies ({expected}) : "
        f"{', '.join(choices)}."
    )

    proficient = set(choices)

    # --- Compétences d'historique : imposées, doublon sans double bonus ---
    background_skills = list(background_entry.get("competences") or [])
    if background_entry.get("todo") and not background_skills:
        trace.append(
            f"Historique {background_entry['nom_fr']} : compétences non "
            "renseignées dans les données (todo tracé : divergence de "
            "sources, voir backgrounds.json)."
        )
    for name in background_skills:
        if name not in SKILL_ABILITY:
            raise ValueError(
                f"Compétence d'historique inconnue : « {name} »."
            )
        if name in proficient:
            trace.append(
                f"Doublon de compétence : « {name} » est donnée à la fois "
                "par la classe et par l'historique — maîtrise comptée une "
                "seule fois (pas de double bonus)."
            )
        else:
            proficient.add(name)
    if background_skills:
        trace.append(
            f"Compétences imposées par l'historique "
            f"{background_entry['nom_fr']} : {', '.join(background_skills)}."
        )

    # --- Compétence bonus d'espèce (Humain) ---
    if species_entry.get("competence_bonus"):
        if bonus_skill:
            if bonus_skill not in SKILL_ABILITY:
                raise ValueError(
                    f"Compétence bonus inconnue : « {bonus_skill} »."
                )
            if bonus_skill in proficient:
                trace.append(
                    f"Compétence bonus d'espèce : « {bonus_skill} » déjà "
                    "maîtrisée — aucun double bonus."
                )
            else:
                proficient.add(bonus_skill)
                trace.append(
                    f"Compétence bonus de l'espèce {species_entry['nom_fr']} "
                    f"(Compétent) : {bonus_skill}."
                )
        else:
            trace.append(
                f"Espèce {species_entry['nom_fr']} : une compétence bonus "
                "reste à choisir (trait Compétent) — paramètre bonus_skill "
                "non fourni."
            )
    elif bonus_skill:
        raise ValueError(
            f"L'espèce {species_entry['nom_fr']} n'accorde pas de "
            "compétence bonus."
        )

    skills = {}
    for name in ALL_SKILLS:
        ability = SKILL_ABILITY[name]
        is_proficient = name in proficient
        total = modifiers[ability] + (bonus if is_proficient else 0)
        skills[name] = {
            "carac": ability,
            "maitrise": is_proficient,
            "total": total,
        }

    # --- Sauvegardes ---
    class_saves = class_entry["sauvegardes"]
    saves = {}
    for code in ABILITIES:
        is_proficient = code in class_saves
        saves[code] = {
            "mod": modifiers[code],
            "maitrise": is_proficient,
            "total": modifiers[code] + (bonus if is_proficient else 0),
        }
    trace.append(
        "Sauvegardes maîtrisées par la classe : "
        + ", ".join(ABILITY_LABELS_FR[c] for c in class_saves) + "."
    )

    # --- Points de vie ---
    hit_die = int(class_entry["de_de_vie"])
    pv_max = hit_die + modifiers["con"]
    trace.append(
        f"PV maximum au niveau {level} : dé de vie maximal ({hit_die}) "
        f"+ modificateur de Constitution ({modifiers['con']:+d}) = {pv_max}."
    )
    pv_species_bonus = int(species_entry.get("pv_bonus_par_niveau", 0)) * level
    if pv_species_bonus:
        pv_max += pv_species_bonus
        trace.append(
            f"Trait d'espèce {species_entry['nom_fr']} : "
            f"+{pv_species_bonus} PV maximum."
        )

    # --- Classe d'armure sans armure ---
    defense = class_entry.get("defense_sans_armure", "standard")
    if defense == "barbare":
        ca = 10 + modifiers["dex"] + modifiers["con"]
        trace.append(
            "CA sans armure (Défense sans armure du Barbare) : 10 + "
            f"Dextérité ({modifiers['dex']:+d}) + Constitution "
            f"({modifiers['con']:+d}) = {ca}."
        )
    elif defense == "moine":
        ca = 10 + modifiers["dex"] + modifiers["sag"]
        trace.append(
            "CA sans armure (Défense sans armure du Moine) : 10 + "
            f"Dextérité ({modifiers['dex']:+d}) + Sagesse "
            f"({modifiers['sag']:+d}) = {ca}."
        )
    else:
        ca = 10 + modifiers["dex"]
        trace.append(
            f"CA sans armure : 10 + Dextérité ({modifiers['dex']:+d}) = {ca}."
        )

    # --- Vitesse / vision (espèce et lignée) ---
    speed = int(species_entry["vitesse_pi"])
    darkvision = int(species_entry["vision_dans_le_noir_pi"])
    lineage_option = _lineage_option(species_entry, lineage)
    if lineage_option:
        if "vitesse_pi" in lineage_option:
            speed = int(lineage_option["vitesse_pi"])
            trace.append(
                f"Lignée {lineage} : vitesse portée à {speed} pi."
            )
        if "vision_dans_le_noir_pi" in lineage_option:
            darkvision = int(lineage_option["vision_dans_le_noir_pi"])
            trace.append(
                f"Lignée {lineage} : vision dans le noir portée à "
                f"{darkvision} pi."
            )

    # --- Incantation ---
    spellcasting = None
    spell_block = class_entry.get("incantation")
    if spell_block:
        ability = spell_block["caracteristique"]
        spellcasting = {
            "caracteristique": ability,
            "dd": 8 + bonus + modifiers[ability],
            "attaque": bonus + modifiers[ability],
            "quotas": {
                "sorts_mineurs_niv1": spell_block["sorts_mineurs_niv1"],
                "sorts_prepares_niv1": spell_block["sorts_prepares_niv1"],
                "emplacements_niv1": spell_block["emplacements_niv1"],
                "type_emplacements": spell_block["type_emplacements"],
                "regime_echange": spell_block["regime_echange"],
                "grimoire_taille": spell_block.get("grimoire_taille"),
                "sorts_toujours_prepares": list(
                    spell_block.get("sorts_toujours_prepares") or []
                ),
            },
        }
        trace.append(
            f"Incantation ({ABILITY_LABELS_FR[ability]}) : DD de sauvegarde "
            f"= 8 + maîtrise (+{bonus}) + modificateur "
            f"({modifiers[ability]:+d}) = {spellcasting['dd']} ; attaque de "
            f"sort = {spellcasting['attaque']:+d}."
        )
        always = spellcasting["quotas"]["sorts_toujours_prepares"]
        if always:
            trace.append(
                "Sorts toujours préparés (hors quota) : "
                + ", ".join(always) + "."
            )

    weapon_masteries = int(class_entry.get("maitrise_armes_niv1", 0))
    if weapon_masteries:
        trace.append(
            f"Maîtrises d'armes au niveau 1 : {weapon_masteries} arme(s) "
            "à déclarer (nombre à vérifier, voir classes.json)."
        )

    return {
        "niveau": level,
        "scores": scores,
        "modificateurs": modifiers,
        "bonus_maitrise": bonus,
        "pv_max": pv_max,
        "des_de_vie": f"{level}d{hit_die}",
        "ca_sans_armure": ca,
        "sauvegardes": saves,
        "competences": skills,
        "competences_maitrisees": sorted(proficient),
        "initiative": modifiers["dex"],
        "perception_passive": 10 + skills["Perception"]["total"],
        "vitesse_pi": speed,
        "vision_dans_le_noir_pi": darkvision,
        "incantation": spellcasting,
        "maitrises_armes_restantes": weapon_masteries,
        "trace": trace,
    }
