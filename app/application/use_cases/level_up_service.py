"""Lot G (2026-12-22) — Moteur de montée de niveau D&D 2024.

Données : app/data/DND_RULES_JSON/class_progression.json (lot B3,
sourcé SRD 5.2/5.2.1 + tables PHB 2024 reproduites — voir le dossier
de recherche). Tunnel en 12 étapes (recherche §7) : le service produit
un PLAN (étapes, automatique vs choix, récap) puis APPLIQUE les choix
validés, journalise la montée et régénère la fiche PDF (versionnée
par l'horodatage du nom de fichier + le journal des niveaux).

Règles multiclasse (recherche §6) : prérequis vérifiés des deux côtés,
gains partiels au 1er niveau d'une nouvelle classe (maîtrises limitées
uniquement, jamais les jets de sauvegarde ni le max du dé de vie),
emplacements combinés (demi-lanceurs arrondis au supérieur, par
classe), Magie de pacte toujours séparée, Attaque supplémentaire non
cumulable.

⚠️ Les 6 points du PHB 2024 non vérifiés en sources ouvertes
(recherche §10) NE sont PAS codés en dur : ils vivent derrière
PHB_UNVERIFIED_FLAGS (tous désactivés) et le moteur suit le
comportement neutre décrit pour chacun.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from app.extensions import db

# ------------------------------------------------------------------
# 6 points PHB ⚠️ (recherche §10) — NE PAS activer sans contrôle du
# PHB imprimé par Jonathan. Tant qu'un flag est False, le moteur
# n'applique PAS la règle concernée (comportement neutre documenté).
# ------------------------------------------------------------------
PHB_UNVERIFIED_FLAGS = {
    # 1. Liste complète des dons épiques (7 seulement dans le SRD) :
    #    False -> seuls les dons épiques sourcés SRD sont proposables,
    #    le tunnel propose « don épique OU autre don » sans liste fermée.
    'epic_boon_full_list': False,
    # 2. Impulsion divine multiclasse : pools séparés ou partagé ?
    #    False -> pools SÉPARÉS par classe (lecture dominante, et
    #    comportement naturel des compteurs par classe du lot B3).
    'channel_divinity_shared_pool': False,
    # 3. Contribution des lanceurs tiers (Chevalier occulte, Escroc
    #    arcanique) au niveau de lanceur multiclasse :
    #    False -> contribution 0 (ignorée, avertissement dans le plan).
    'third_caster_contribution': False,
    # 4. Repos long : récupération de TOUS les dés de vie (2024) :
    #    hors périmètre du tunnel ; flag conservé pour le moteur de repos.
    'long_rest_all_hit_dice': False,
    # 5. Éligibilité aux dons épiques sur le niveau TOTAL en multiclasse :
    #    False -> le don épique exige le niveau 19 DANS LA CLASSE du
    #    niveau gagné (comportement conservateur).
    'epic_boon_on_total_level': False,
    # 6. Repos long interrompu >= 1 h -> bénéfices d'un Repos court :
    #    hors périmètre du tunnel ; flag conservé pour le moteur de repos.
    'long_rest_interruption_short_rest_benefit': False,
}

ABILITY_COLUMNS = {
    'strength': 'force',
    'dexterity': 'dexterite',
    'constitution': 'constitution',
    'intelligence': 'intelligence',
    'wisdom': 'sagesse',
    'charisma': 'charisme',
}

_DATA_DIR = Path(__file__).resolve().parents[2] / 'data' / 'DND_RULES_JSON'
_PROGRESSION = None


def _load_progression():
    global _PROGRESSION
    if _PROGRESSION is None:
        _PROGRESSION = json.loads(
            (_DATA_DIR / 'class_progression.json').read_text(encoding='utf-8'))
    return _PROGRESSION


def ability_modifier(score):
    return (int(score) - 10) // 2


class LevelUpError(RuntimeError):
    pass


class LevelUpService:
    """Planification et application d'une montée de niveau."""

    # ---------------- accès données ----------------
    @staticmethod
    def class_data(class_id):
        return _load_progression()['classes'].get(class_id)

    @staticmethod
    def level_entry(class_id, level):
        data = LevelUpService.class_data(class_id)
        if not data or not (1 <= int(level) <= 20):
            return None
        return data['levels'][int(level) - 1]

    @staticmethod
    def character_classes(character):
        """{class_id: {'level': n, 'subclass_id': ...}} du personnage.

        Source : class_levels_json (lot G) ; repli monoclasse depuis
        character_class/level historiques (aucune perte : le repli est
        matérialisé en JSON à la première application).
        """
        raw = getattr(character, 'class_levels_json', None)
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed:
                    return parsed
            except (TypeError, ValueError):
                pass
        class_id = (getattr(character, 'character_class', None) or '').strip().lower()
        known = _load_progression()['classes']
        if class_id in known:
            return {class_id: {'level': int(getattr(character, 'level', 1) or 1),
                               'subclass_id': getattr(character, 'subclass_id', None)}}
        return {}

    @staticmethod
    def total_level(classes):
        return sum(int(v.get('level', 0)) for v in classes.values())

    @staticmethod
    def abilities_of(character):
        return {
            en: int(getattr(character, fr, 10) or 10)
            for en, fr in ABILITY_COLUMNS.items()
        }

    # ---------------- multiclasse ----------------
    @staticmethod
    def check_multiclass_prereqs(abilities, classes, new_class_id):
        """Prérequis vérifiés pour la nouvelle classe ET pour chaque
        classe déjà possédée (recherche §6.1)."""
        missing = []

        def _check(class_id, context):
            data = LevelUpService.class_data(class_id)
            if not data:
                missing.append(f'{context}: classe inconnue {class_id}')
                return
            prereq = data.get('mc_prereq') or {}
            if 'any_of' in prereq:
                if not any(all(abilities.get(k, 0) >= v for k, v in option.items())
                           for option in prereq['any_of']):
                    missing.append(
                        f'{context}: {" ou ".join("/".join(f"{k} {v}" for k, v in o.items()) for o in prereq["any_of"])} requis')
                return
            for ability, minimum in prereq.items():
                if abilities.get(ability, 0) < minimum:
                    missing.append(f'{context}: {ability} {minimum} requis '
                                   f'(actuel {abilities.get(ability, 0)})')

        _check(new_class_id, f'Nouvelle classe {new_class_id}')
        for owned in classes:
            if owned != new_class_id:
                _check(owned, f'Classe actuelle {owned}')
        return {'ok': not missing, 'missing': missing}

    @staticmethod
    def effective_caster_level(classes):
        """Niveau de lanceur multiclasse (recherche §6.4) : complets +
        moitié des demi-lanceurs ARRONDIE AU SUPÉRIEUR, par classe.
        Magie de pacte exclue (pool séparé). Lanceurs tiers : ignorés
        tant que le flag PHB n'est pas vérifié."""
        level = 0
        warnings = []
        for class_id, info in classes.items():
            data = LevelUpService.class_data(class_id)
            if not data:
                continue
            caster = data.get('caster_type')
            lvl = int(info.get('level', 0))
            if caster == 'full':
                level += lvl
            elif caster == 'half':
                level += math.ceil(lvl / 2)
            elif caster == 'pact':
                pass  # séparé, jamais dans le calcul
            elif caster == 'third' and not PHB_UNVERIFIED_FLAGS['third_caster_contribution']:
                warnings.append(
                    f'{class_id} : lanceur tiers ignoré (point PHB non vérifié, flag désactivé)')
        return level, warnings

    @staticmethod
    def spell_slots(classes):
        """Emplacements selon le contexte : monoclasse (table propre),
        multiclasse (table lanceur complet indexée par le niveau de
        lanceur effectif), pacte toujours séparé."""
        tables = _load_progression()['shared_tables']
        casters = {cid: info for cid, info in classes.items()
                   if (LevelUpService.class_data(cid) or {}).get('caster_type') in ('full', 'half')}
        result = {'slots': None, 'pact': None, 'caster_level': None}
        if len(casters) == 1:
            class_id, info = next(iter(casters.items()))
            entry = LevelUpService.level_entry(class_id, info['level'])
            result['slots'] = entry.get('spell_slots') if entry else None
            result['caster_level'] = int(info['level'])
        elif len(casters) > 1:
            eff, _warnings = LevelUpService.effective_caster_level(classes)
            result['caster_level'] = eff
            if eff >= 1:
                result['slots'] = tables['full_caster_slots'][eff - 1]
        if 'warlock' in classes:
            entry = LevelUpService.level_entry('warlock', classes['warlock']['level'])
            counters = (entry or {}).get('counters', {})
            result['pact'] = {
                'slots': counters.get('pact_slots'),
                'slot_level': counters.get('pact_slot_level'),
            }
        return result

    # ---------------- plan (tunnel 12 étapes) ----------------
    @staticmethod
    def build_plan(character, target_class_id, hp_mode='fixed', hp_roll=None):
        classes = LevelUpService.character_classes(character)
        abilities = LevelUpService.abilities_of(character)
        data = LevelUpService.class_data(target_class_id)
        if not data:
            raise LevelUpError(f'Classe inconnue : {target_class_id}')
        is_new_class = target_class_id not in classes
        current_class_level = int(classes.get(target_class_id, {}).get('level', 0))
        new_class_level = current_class_level + 1
        if new_class_level > 20:
            raise LevelUpError(f'{target_class_id} est déjà au niveau 20.')
        total_before = LevelUpService.total_level(classes)
        total_after = total_before + 1
        if total_after > 20:
            raise LevelUpError('Niveau total maximum (20) déjà atteint.')

        entry = LevelUpService.level_entry(target_class_id, new_class_level)
        tables = _load_progression()['shared_tables']
        pb_before = tables['proficiency_bonus_by_total_level'][total_before - 1] if total_before >= 1 else 2
        pb_after = tables['proficiency_bonus_by_total_level'][total_after - 1]

        con_mod = ability_modifier(abilities['constitution'])
        if hp_mode == 'roll':
            if hp_roll is None or not (1 <= int(hp_roll) <= data['hit_die']):
                raise LevelUpError('Jet de dé de vie invalide pour cette classe.')
            hp_gain = max(1, int(hp_roll) + con_mod)
        else:
            hp_gain = max(1, data['fixed_hp'] + con_mod)

        prereq = {'ok': True, 'missing': []}
        if is_new_class:
            prereq = LevelUpService.check_multiclass_prereqs(abilities, classes, target_class_id)

        steps = [
            {'key': 'trigger', 'title': 'Déclencheur',
             'automatic': [f'Niveau total {total_before} → {total_after}'],
             'choices': [], 'recap': f'Niveau {total_after} disponible'},
            {'key': 'multiclass_check', 'title': 'Contrôle multiclasse',
             'automatic': (['Prérequis vérifiés des deux côtés'] if is_new_class
                           else ['Même classe : pas de contrôle multiclasse']),
             'choices': [],
             'recap': ('Prérequis OK' if prereq['ok'] else 'Prérequis manquants : ' + ' ; '.join(prereq['missing']))},
            {'key': 'hit_points', 'title': 'Points de vie',
             'automatic': [f'+1 dé de vie (d{data["hit_die"]}) dans la réserve'],
             'choices': [{'key': 'hp_mode', 'label': 'Valeur fixe ou jet du dé'}],
             'recap': f'+{hp_gain} PV (max passe à {(character.hp_max or 0) + hp_gain})'},
            {'key': 'proficiency', 'title': 'Bonus de maîtrise',
             'automatic': ([f'Bonus de maîtrise +{pb_before} → +{pb_after}']
                           if pb_after != pb_before else [f'Bonus de maîtrise inchangé (+{pb_after})']),
             'choices': [], 'recap': f'Bonus de maîtrise +{pb_after}'},
            {'key': 'class_features', 'title': 'Aptitudes de classe',
             'automatic': [f'Tu gagnes : {name}' for name in entry.get('features', [])]
                          + [f'{k} = {v}' for k, v in entry.get('counters', {}).items()],
             'choices': [], 'recap': f'{len(entry.get("features", []))} aptitude(s) gagnée(s)'},
            {'key': 'subclass', 'title': 'Sous-classe',
             'automatic': (['Niveau d\'aptitude de sous-classe pour cette classe']
                           if entry.get('subclass_feature') and not entry.get('subclass_choice') else []),
             'choices': ([{'key': 'subclass_id', 'label': 'Choix de la sous-classe (niveau 3)'}]
                         if entry.get('subclass_choice') else []),
             'recap': 'Sous-classe à choisir' if entry.get('subclass_choice') else '—'},
            {'key': 'feat_or_asi', 'title': 'Don / Amélioration de caractéristiques',
             'automatic': [],
             'choices': ([{'key': 'asi_or_feat', 'label': 'ASI (+2 ou +1/+1, max 20) ou don général'}]
                         if entry.get('asi_or_feat') else []),
             'recap': 'Choix de don/ASI' if entry.get('asi_or_feat') else '—'},
            {'key': 'epic_boon', 'title': 'Don épique',
             'automatic': [],
             'choices': ([{'key': 'epic_boon', 'label': 'Don épique (+1, max 30) ou autre don'}]
                         if entry.get('epic_boon') else []),
             'recap': 'Don épique (niveau 19)' if entry.get('epic_boon') else '—'},
            {'key': 'spells', 'title': 'Sorts',
             'automatic': [],
             'choices': [],
             'recap': '—'},
            {'key': 'weapon_mastery', 'title': 'Maîtrise d\'arme',
             'automatic': ([f'Maîtrises d\'arme : {entry["counters"]["weapon_mastery"]}']
                           if 'weapon_mastery' in entry.get('counters', {}) else []),
             'choices': [], 'recap': '—'},
            {'key': 'class_choices', 'title': 'Choix de classe',
             'automatic': [],
             'choices': ([{'key': 'invocations', 'label': 'Invocations occultes'}]
                         if target_class_id == 'warlock' else [])
                        + ([{'key': 'metamagic', 'label': 'Options de Métamagie'}]
                           if target_class_id == 'sorcerer' and new_class_level in (2, 10, 17) else []),
             'recap': '—'},
            {'key': 'summary', 'title': 'Récapitulatif final',
             'automatic': ['Régénération de la fiche PDF (versionnée) à la validation'],
             'choices': [], 'recap': 'Voici ce que tu gagnes'},
        ]
        # Étape sorts remplie depuis les tables
        slots_info = LevelUpService.spell_slots(
            {**classes, target_class_id: {'level': new_class_level}})
        spell_lines = []
        if entry.get('prepared_spells'):
            spell_lines.append(f"Sorts préparés : {entry['prepared_spells']} (table de la classe)")
        if entry.get('cantrips_known'):
            spell_lines.append(f"Tours de magie connus : {entry['cantrips_known']}")
        if slots_info.get('slots'):
            spell_lines.append(f"Emplacements : {slots_info['slots']}")
        if slots_info.get('pact'):
            spell_lines.append(
                f"Magie de pacte (séparée) : {slots_info['pact']['slots']} emplacement(s) "
                f"de niveau {slots_info['pact']['slot_level']}")
        steps[8]['automatic'] = spell_lines
        steps[8]['recap'] = ' ; '.join(spell_lines) if spell_lines else '—'

        return {
            'target_class': target_class_id,
            'is_new_class': is_new_class,
            'class_level_before': current_class_level,
            'class_level_after': new_class_level,
            'total_level_before': total_before,
            'total_level_after': total_after,
            'hp_gain': hp_gain,
            'hp_mode': hp_mode,
            'prereq': prereq,
            'multiclass_proficiencies_gained': (data.get('multiclass_proficiencies_gained')
                                                if is_new_class else []),
            'steps': steps,
            'entry': entry,
        }

    # ---------------- application ----------------
    @staticmethod
    def apply_level_up(character, target_class_id, choices=None, upload_folder=None):
        """Applique le plan validé. choices : hp_mode, hp_roll,
        subclass_id, asi {ability: delta}, feat_id, epic_boon_ability.
        Journalise et régénère le PDF si upload_folder est fourni."""
        choices = choices or {}
        plan = LevelUpService.build_plan(
            character, target_class_id,
            hp_mode=choices.get('hp_mode', 'fixed'),
            hp_roll=choices.get('hp_roll'))
        if plan['is_new_class'] and not plan['prereq']['ok']:
            raise LevelUpError('Prérequis de multiclassage non remplis : '
                               + ' ; '.join(plan['prereq']['missing']))

        classes = LevelUpService.character_classes(character)
        entry_info = dict(classes.get(target_class_id, {'level': 0}))
        entry_info['level'] = plan['class_level_after']
        if choices.get('subclass_id'):
            entry_info['subclass_id'] = choices['subclass_id']
        classes[target_class_id] = entry_info

        con_before = ability_modifier(LevelUpService.abilities_of(character)['constitution'])

        # ASI / don
        asi = choices.get('asi') or {}
        for ability, delta in asi.items():
            column = ABILITY_COLUMNS.get(ability)
            if not column:
                continue
            cap = 30 if choices.get('epic_boon_ability') == ability else 20
            setattr(character, column,
                    min(cap, int(getattr(character, column, 10)) + int(delta)))

        hp_gain = plan['hp_gain']
        # PV rétroactifs si le modificateur de Constitution augmente
        con_after = ability_modifier(LevelUpService.abilities_of(character)['constitution'])
        retro = 0
        if con_after > con_before:
            retro = (con_after - con_before) * plan['total_level_after']
            hp_gain += retro

        character.hp_max = int(character.hp_max or 0) + hp_gain
        character.hp_current = min(character.hp_max,
                                   int(character.hp_current or 0) + hp_gain)
        character.level = plan['total_level_after']
        character.class_levels_json = json.dumps(classes, ensure_ascii=False)

        history = []
        if getattr(character, 'level_history_json', None):
            try:
                history = json.loads(character.level_history_json) or []
            except (TypeError, ValueError):
                history = []
        record = {
            'date': datetime.utcnow().isoformat(),
            'class_id': target_class_id,
            'class_level_after': plan['class_level_after'],
            'total_level_after': plan['total_level_after'],
            'hp_gain': hp_gain,
            'hp_retroactive_con': retro,
            'features': plan['entry'].get('features', []),
            'subclass_id': choices.get('subclass_id'),
            'feat_id': choices.get('feat_id'),
            'asi': asi,
            'pdf_filename': None,
        }

        db.session.flush()
        if upload_folder:
            from app.application.use_cases.template_service import TemplateService
            TemplateService.generate_character_sheet_pdf(character.id, upload_folder)
            record['pdf_filename'] = character.pdf_filename
        history.append(record)
        character.level_history_json = json.dumps(history, ensure_ascii=False)
        db.session.commit()
        return {'plan': plan, 'record': record}
