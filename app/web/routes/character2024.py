# -*- coding: utf-8 -*-
"""Assistant de création de personnage D&D 2024 (lot 2 de la refonte).

Nouveau tunnel en 5 étapes alignées sur le PHB 2024 (§8.4 du document de
refonte) : Classe -> Origine -> Caractéristiques -> Alignement -> Détails,
avec validation bloquante à chaque étape et calculs délégués au moteur
pur ``app.domain.rules2024``.

L'ancien tunnel (``template.py`` / ``character_creation_guided.html``)
n'est ni modifié ni contourné : ce blueprint est indépendant.

Création finale : le personnage est créé via
``CharacterService.create_character`` (point d'entrée applicatif existant
qui construit directement un ``CharacterTemplate`` avec le même mapping
de champs que les listes et la fiche existantes). Le service historique
``TemplateService.create_character_template`` a été écarté : il consomme
le payload de formulaire de l'ancien tunnel et sa validation propre, ce
qui aurait couplé l'assistant 2024 à l'ancien format. Le build complet
(draft + fiche calculée + trace) est stocké en JSON dans le champ
``notes`` du modèle, faute de champ JSON dédié sur ``CharacterTemplate``.
"""

import json
import random

from flask import (
    Blueprint, flash, g, redirect, render_template, request, session, url_for,
)

from app.application.use_cases.character_service import CharacterService
from app.domain import rules2024 as rules
from app.utils.decorators import login_required

bp = Blueprint("character2024", __name__, url_prefix="/personnages-2024")

SESSION_KEY = "wizard2024"

ALIGNMENTS = [
    "Loyal Bon", "Neutre Bon", "Chaotique Bon",
    "Loyal Neutre", "Neutre", "Chaotique Neutre",
    "Loyal Mauvais", "Neutre Mauvais", "Chaotique Mauvais",
]

# Code moteur -> nom de champ du modèle CharacterTemplate.
ABILITY_FIELDS = {
    "for": "force",
    "dex": "dexterite",
    "con": "constitution",
    "int": "intelligence",
    "sag": "sagesse",
    "cha": "charisme",
}


# ---------------------------------------------------------------------------
# Brouillon en session et garde d'ordre des étapes
# ---------------------------------------------------------------------------

def _draft():
    """Retourne le brouillon de l'assistant (dict JSON-sérialisable)."""
    return session.get(SESSION_KEY, {})


def _save_draft(draft):
    session[SESSION_KEY] = draft
    session.modified = True


def _final_scores(draft):
    """Calcule les scores finaux (base + augmentations) ou lève ValueError."""
    step3 = draft.get("step3") or {}
    step2 = draft.get("step2") or {}
    if not step3.get("base_scores") or not step2.get("background_id"):
        raise ValueError("Caractéristiques incomplètes.")
    return rules.apply_background_increases(
        step3["base_scores"], step2["background_id"], step3["allocation"],
    )


def _step_complete(draft, step):
    """Dit si une étape du brouillon est complète et valide."""
    data = draft.get(f"step{step}") or {}
    try:
        if step == 1:
            if not data.get("class_id"):
                return False
            class_entry = rules.get_class(data["class_id"])
            choices = data.get("skill_choices") or []
            if len(choices) != class_entry["competences"]["nombre"]:
                return False
            if any(c not in class_entry["competences"]["liste"] for c in choices):
                return False
            return len(data.get("weapon_masteries") or []) == \
                class_entry["maitrise_armes_niv1"]
        if step == 2:
            if not data.get("background_id") or not data.get("species_id"):
                return False
            species = rules.get_species(data["species_id"])
            if species.get("lignee") and not data.get("lineage"):
                return False
            languages = data.get("languages") or []
            return len(languages) == 2 and len(set(languages)) == 2
        if step == 3:
            _final_scores(draft)
            return True
        if step == 4:
            return data.get("alignment") in ALIGNMENTS
        if step == 5:
            return bool((data.get("name") or "").strip())
    except (ValueError, KeyError, TypeError):
        return False
    return False


def _first_incomplete(draft, upto=5):
    """Première étape incomplète parmi 1..upto (None si toutes complètes)."""
    for step in range(1, upto + 1):
        if not _step_complete(draft, step):
            return step
    return None


def _guard(step):
    """Redirige vers la première étape incomplète si on saute une étape."""
    draft = _draft()
    incomplete = _first_incomplete(draft, upto=step - 1)
    if incomplete is not None:
        flash(
            "Terminez d'abord l'étape "
            f"{incomplete} avant d'accéder à l'étape {step}.",
            "error",
        )
        return redirect(url_for(f"character2024.step{incomplete}"))
    return None


def _render(step_template, step, errors=None, **context):
    return render_template(
        step_template,
        step=step,
        draft=_draft(),
        errors=errors or {},
        classes=rules.load_classes(),
        backgrounds=rules.load_backgrounds(),
        species_all=rules.load_species(),
        languages=rules.load_languages(),
        abilities=rules.ABILITIES,
        ability_labels=rules.ABILITY_LABELS_FR,
        all_skills=rules.ALL_SKILLS,
        standard_array=rules.STANDARD_ARRAY,
        alignments=ALIGNMENTS,
        **context,
    )


# ---------------------------------------------------------------------------
# Étape 1 — Classe
# ---------------------------------------------------------------------------

@bp.route("/")
@login_required
def index():
    """Point d'entrée de l'assistant : première étape incomplète."""
    incomplete = _first_incomplete(_draft())
    return redirect(url_for(f"character2024.step{incomplete or 1}"))


@bp.route("/etape/1", methods=["GET", "POST"])
@login_required
def step1():
    """Étape 1 : classe, compétences de classe, maîtrises d'armes."""
    errors = {}
    if request.method == "POST":
        class_id = request.form.get("class_id", "")
        if class_id not in rules.load_classes():
            errors["class_id"] = "Choisissez une classe parmi les 12 proposées."
            return _render("character2024/step1_classe.html", 1, errors)
        class_entry = rules.get_class(class_id)
        choices = request.form.getlist(f"skill_{class_id}")
        expected = class_entry["competences"]["nombre"]
        if len(choices) != expected:
            errors["skill_choices"] = (
                f"Choisissez exactement {expected} compétence(s) de classe "
                f"pour {class_entry['nom_fr']} (reçu : {len(choices)})."
            )
        elif any(c not in class_entry["competences"]["liste"] for c in choices):
            errors["skill_choices"] = (
                "Une compétence choisie n'appartient pas à la liste de "
                f"classe de {class_entry['nom_fr']}."
            )
        masteries = []
        count = class_entry["maitrise_armes_niv1"]
        for i in range(1, count + 1):
            value = request.form.get(f"weapon_{class_id}_{i}", "").strip()
            if value:
                masteries.append(value)
        if count and len(masteries) != count:
            errors["weapon_masteries"] = (
                f"Déclarez les {count} arme(s) de maîtrise d'armes de "
                f"{class_entry['nom_fr']}."
            )
        if not errors:
            draft = _draft()
            draft["step1"] = {
                "class_id": class_id,
                "skill_choices": choices,
                "weapon_masteries": masteries,
            }
            _save_draft(draft)
            return redirect(url_for("character2024.step2"))
    return _render("character2024/step1_classe.html", 1, errors)


# ---------------------------------------------------------------------------
# Étape 2 — Origine (historique, espèce, langues)
# ---------------------------------------------------------------------------

@bp.route("/etape/2", methods=["GET", "POST"])
@login_required
def step2():
    """Étape 2 : historique, espèce (+ lignée), langues (Commun + 2)."""
    guard = _guard(2)
    if guard:
        return guard
    errors = {}
    if request.method == "POST":
        background_id = request.form.get("background_id", "")
        species_id = request.form.get("species_id", "")
        if background_id not in rules.load_backgrounds():
            errors["background_id"] = "Choisissez un historique."
        if species_id not in rules.load_species():
            errors["species_id"] = "Choisissez une espèce."
        lineage = ""
        if not errors:
            species = rules.get_species(species_id)
            if species.get("lignee"):
                lineage = request.form.get(f"lineage_{species_id}", "")
                valid = [
                    o["nom"] if isinstance(o, dict) else o
                    for o in species["lignee"]["options"]
                ]
                if lineage not in valid:
                    errors["lineage"] = (
                        f"Choisissez une lignée pour "
                        f"{species['nom_fr']} ({species['lignee']['type']})."
                    )
        languages = request.form.getlist("language")
        known_ids = {lang["id"] for lang in rules.load_languages()}
        if len(languages) != 2:
            errors["languages"] = (
                "Choisissez exactement 2 langues en plus du Commun "
                f"(reçu : {len(languages)})."
            )
        elif len(set(languages)) != 2:
            errors["languages"] = "Les deux langues choisies doivent être distinctes."
        elif any(lang not in known_ids or lang == "common" for lang in languages):
            errors["languages"] = "Langue inconnue, ou Commun déjà imposé."
        bonus_skill = request.form.get("bonus_skill", "").strip()
        if not errors and species_id == "human":
            if bonus_skill and bonus_skill not in rules.ALL_SKILLS:
                errors["bonus_skill"] = "Compétence bonus inconnue."
        if not errors:
            draft = _draft()
            draft["step2"] = {
                "background_id": background_id,
                "species_id": species_id,
                "lineage": lineage,
                "languages": languages,
                "bonus_skill": bonus_skill if species_id == "human" else "",
            }
            _save_draft(draft)
            return redirect(url_for("character2024.step3"))
    return _render("character2024/step2_origine.html", 2, errors)


# ---------------------------------------------------------------------------
# Étape 3 — Caractéristiques
# ---------------------------------------------------------------------------

@bp.route("/etape/3", methods=["GET", "POST"])
@login_required
def step3():
    """Étape 3 : méthode de génération, assignation, augmentations."""
    guard = _guard(3)
    if guard:
        return guard
    draft = _draft()
    errors = {}
    rolls = (draft.get("step3") or {}).get("rolls") or []
    if request.method == "POST":
        if request.form.get("action") == "lancer":
            rolls = rules.generate_ability_rolls(random.Random())
            step3_data = dict(draft.get("step3") or {})
            step3_data["rolls"] = rolls
            step3_data["method"] = "jets"
            draft["step3"] = step3_data
            _save_draft(draft)
            return _render("character2024/step3_caracteristiques.html", 3,
                           errors, rolls=rolls)
        method = request.form.get("method", "")
        base_scores = {}
        parse_error = None
        for code in rules.ABILITIES:
            raw = request.form.get(f"score_{code}", "")
            try:
                base_scores[code] = int(raw)
            except (TypeError, ValueError):
                parse_error = (
                    f"Valeur manquante ou non numérique pour "
                    f"{rules.ABILITY_LABELS_FR[code]}."
                )
        if parse_error:
            errors["scores"] = parse_error
        elif method == "standard":
            try:
                rules.validate_standard_array(base_scores)
            except ValueError as exc:
                errors["scores"] = str(exc)
        elif method == "points":
            try:
                rules.validate_point_buy(base_scores)
            except ValueError as exc:
                errors["scores"] = str(exc)
        elif method == "jets":
            if not rolls:
                errors["scores"] = (
                    "Lancez d'abord les dés (bouton « Lancer »), puis "
                    "assignez les 6 résultats obtenus."
                )
            elif sorted(base_scores.values()) != sorted(rolls):
                errors["scores"] = (
                    "L'assignation doit utiliser exactement les 6 résultats "
                    f"lancés : {', '.join(str(v) for v in rolls)}."
                )
        else:
            errors["method"] = "Choisissez une méthode de génération."

        allocation = None
        if not errors:
            mode = request.form.get("bonus_mode", "")
            if mode == "2_1":
                allocation = {
                    "mode": "2_1",
                    "plus2": request.form.get("plus2", ""),
                    "plus1": request.form.get("plus1", ""),
                }
            elif mode == "1_1_1":
                background = rules.get_background(draft["step2"]["background_id"])
                allocation = {
                    "mode": "1_1_1",
                    "abilities": list(background["caracteristiques"]),
                }
            else:
                errors["allocation"] = (
                    "Choisissez la répartition des augmentations "
                    "d'historique : +2/+1 ou +1/+1/+1."
                )
        final = None
        if not errors:
            try:
                final = rules.apply_background_increases(
                    base_scores, draft["step2"]["background_id"], allocation,
                )
            except ValueError as exc:
                errors["allocation"] = str(exc)
        if not errors:
            draft["step3"] = {
                "method": method,
                "base_scores": base_scores,
                "allocation": allocation,
                "rolls": rolls,
                "final_scores": final,
            }
            _save_draft(draft)
            return redirect(url_for("character2024.step4"))
    return _render("character2024/step3_caracteristiques.html", 3,
                   errors, rolls=rolls)


# ---------------------------------------------------------------------------
# Étape 4 — Alignement
# ---------------------------------------------------------------------------

@bp.route("/etape/4", methods=["GET", "POST"])
@login_required
def step4():
    """Étape 4 : alignement (aucun effet mécanique)."""
    guard = _guard(4)
    if guard:
        return guard
    errors = {}
    if request.method == "POST":
        alignment = request.form.get("alignment", "")
        if alignment not in ALIGNMENTS:
            errors["alignment"] = "Choisissez un alignement dans la grille."
        else:
            draft = _draft()
            draft["step4"] = {"alignment": alignment}
            _save_draft(draft)
            return redirect(url_for("character2024.step5"))
    return _render("character2024/step4_alignement.html", 4, errors)


# ---------------------------------------------------------------------------
# Étape 5 — Détails (nom, équipement, sorts, babiole)
# ---------------------------------------------------------------------------

def _spell_context(draft):
    """Retourne le bloc d'incantation de la classe choisie (ou None)."""
    class_id = (draft.get("step1") or {}).get("class_id")
    if not class_id:
        return None
    return rules.get_class(class_id).get("incantation")


def _collect_spells(form, prefix, count):
    """Lit ``count`` champs texte de sorts (préfixe_1 .. préfixe_count)."""
    return [form.get(f"{prefix}_{i}", "").strip() for i in range(1, count + 1)]


@bp.route("/etape/5", methods=["GET", "POST"])
@login_required
def step5():
    """Étape 5 : nom, apparence/histoire, équipement, sorts, babiole."""
    guard = _guard(5)
    if guard:
        return guard
    draft = _draft()
    errors = {}
    spell_block = _spell_context(draft)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            errors["name"] = "Le nom du personnage est obligatoire."
        equip_class = request.form.get("equip_class", "")
        if equip_class not in ("paquetage", "or"):
            errors["equip_class"] = "Choisissez l'équipement de classe : paquetage ou or."
        equip_background = request.form.get("equip_background", "")
        if equip_background not in ("paquetage", "or"):
            errors["equip_background"] = (
                "Choisissez l'équipement d'historique : paquetage ou 50 po."
            )
        cantrips, prepared, spellbook = [], [], []
        if spell_block:
            cantrips = _collect_spells(
                request.form, "cantrip", spell_block["sorts_mineurs_niv1"])
            if spell_block["sorts_mineurs_niv1"] and (
                    any(not s for s in cantrips)
                    or len(set(c.lower() for c in cantrips)) != len(cantrips)):
                errors["cantrips"] = (
                    f"Renseignez les {spell_block['sorts_mineurs_niv1']} "
                    "sorts mineurs, sans doublon."
                )
            if spell_block.get("grimoire_taille"):
                spellbook = _collect_spells(
                    request.form, "spellbook", spell_block["grimoire_taille"])
                prepared = _collect_spells(
                    request.form, "prepared", spell_block["sorts_prepares_niv1"])
                if any(not s for s in spellbook) or \
                        len(set(s.lower() for s in spellbook)) != len(spellbook):
                    errors["spellbook"] = (
                        f"Le grimoire doit contenir exactement "
                        f"{spell_block['grimoire_taille']} sorts distincts."
                    )
                elif any(not s for s in prepared):
                    errors["prepared"] = (
                        f"Renseignez les {spell_block['sorts_prepares_niv1']} "
                        "sorts préparés."
                    )
                elif any(p.lower() not in [s.lower() for s in spellbook]
                         for p in prepared):
                    errors["prepared"] = (
                        "Chaque sort préparé du Magicien doit figurer dans "
                        "son grimoire."
                    )
            else:
                prepared = _collect_spells(
                    request.form, "prepared", spell_block["sorts_prepares_niv1"])
                if any(not s for s in prepared) or \
                        len(set(p.lower() for p in prepared)) != len(prepared):
                    errors["prepared"] = (
                        f"Renseignez les {spell_block['sorts_prepares_niv1']} "
                        "sorts préparés, sans doublon."
                    )
        if not errors:
            draft["step5"] = {
                "name": name,
                "appearance": request.form.get("appearance", "").strip(),
                "story": request.form.get("story", "").strip(),
                "equip_class": equip_class,
                "equip_background": equip_background,
                "cantrips": cantrips,
                "prepared": prepared,
                "spellbook": spellbook,
                "trinket": request.form.get("trinket") == "on",
            }
            _save_draft(draft)
            return redirect(url_for("character2024.recap"))
    return _render("character2024/step5_details.html", 5, errors,
                   spell_block=spell_block)


# ---------------------------------------------------------------------------
# Récapitulatif et création
# ---------------------------------------------------------------------------

def _build_sheet(draft):
    """Calcule la fiche via le moteur à partir du brouillon complet."""
    step1, step2 = draft["step1"], draft["step2"]
    final = _final_scores(draft)
    return rules.compute_sheet(
        step1["class_id"], step2["species_id"], step2["background_id"],
        final, step1["skill_choices"],
        bonus_skill=step2.get("bonus_skill") or None,
        lineage=step2.get("lineage") or None,
    )


@bp.route("/recapitulatif", methods=["GET", "POST"])
@login_required
def recap():
    """Récapitulatif calculé par le moteur, puis création du personnage."""
    draft = _draft()
    incomplete = _first_incomplete(draft)
    if incomplete is not None:
        flash(f"Terminez d'abord l'étape {incomplete}.", "error")
        return redirect(url_for(f"character2024.step{incomplete}"))
    sheet = _build_sheet(draft)

    if request.method == "POST":
        step1, step2, step4, step5 = (
            draft["step1"], draft["step2"], draft["step4"], draft["step5"])
        class_entry = rules.get_class(step1["class_id"])
        species_entry = rules.get_species(step2["species_id"])
        background_entry = rules.get_background(step2["background_id"])
        final = _final_scores(draft)

        race_label = species_entry["nom_fr"]
        if step2.get("lineage"):
            race_label += f" ({step2['lineage']})"
        language_names = ["Commun"] + [
            next(lang["nom_fr"] for lang in rules.load_languages()
                 if lang["id"] == lang_id)
            for lang_id in step2["languages"]
        ]
        gold_class = class_entry["or_depart_po"]
        equipment_lines = [
            "Équipement de classe : " + (
                "Paquetage de classe" if step5["equip_class"] == "paquetage"
                else f"Or de départ : {gold_class} po"),
            "Équipement d'historique : " + (
                "Paquetage d'historique"
                if step5["equip_background"] == "paquetage"
                else "Or de départ : 50 po"),
        ]
        if step1.get("weapon_masteries"):
            equipment_lines.append(
                "Maîtrises d'armes : " + ", ".join(step1["weapon_masteries"]))
        if step5.get("trinket"):
            equipment_lines.append("Babiole gratuite : oui")

        build = {
            "regles": "dnd_2024",
            "assistant": "personnages-2024 (lot 2)",
            "draft": draft,
            "fiche_calculee": sheet,
        }
        kwargs = {
            "name": step5["name"],
            "character_type": "PJ",
            "character_class": class_entry["nom_fr"],
            "race": race_label,
            "level": 1,
            "alignment": step4["alignment"],
            "languages": ", ".join(language_names),
            "hp_max": sheet["pv_max"],
            "hp_current": sheet["pv_max"],
            "ac_base": sheet["ca_sans_armure"],
            "initiative_bonus": sheet["initiative"],
            "skill_proficiencies": ", ".join(sheet["competences_maitrisees"]),
            "equipment": "\n".join(equipment_lines),
            "character_appearance": step5.get("appearance") or None,
            "background_story": step5.get("story") or None,
            "notes": json.dumps(build, ensure_ascii=False),
            "additional_features_traits": (
                f"Historique : {background_entry['nom_fr']} — don d'origine : "
                f"{background_entry['don_origine'].get('nom_fr') or background_entry['don_origine']['nom_en']}"
            ),
        }
        for code, field in ABILITY_FIELDS.items():
            kwargs[field] = final[code]
            kwargs[f"maitrise_{field}"] = code in class_entry["sauvegardes"]
        if sheet["incantation"]:
            kwargs["spellcasting_class"] = class_entry["nom_fr"]
            kwargs["spellcasting_ability"] = rules.ABILITY_LABELS_FR[
                sheet["incantation"]["caracteristique"]]
            kwargs["spell_save_dc"] = sheet["incantation"]["dd"]
            kwargs["spell_attack_bonus"] = sheet["incantation"]["attaque"]
            kwargs["selected_cantrips"] = ", ".join(step5.get("cantrips") or [])
            kwargs["selected_level_1_spells"] = ", ".join(
                step5.get("prepared") or [])

        character = CharacterService.create_character(
            owner_id=g.current_user.id, **kwargs)
        session.pop(SESSION_KEY, None)
        flash(f"✅ {character.name} créé avec l'assistant 2024.", "success")
        return redirect(url_for("template.character_profile", id=character.id))

    return _render("character2024/recap.html", 6, sheet=sheet)
