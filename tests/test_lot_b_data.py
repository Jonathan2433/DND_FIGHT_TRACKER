"""Lot B (2026-12-22) — Données de référence complètes.

B1 : associations sorts<->classes niveaux 2-9 (sources 2024 : SRD 5.2
+ PHB 2024 via wikidot, voir data-staging/RAPPORT-B1.md).
B2 : catalogue des dons généraux 2024 branché dans les règles de choix.
B3 : capacités de classe niveaux 2-20 structurées (class_progression).
B4 : contrôle de cohérence automatisé — pour chaque classe, le
catalogue servi couvre les niveaux attendus ; critère du cadrage :
un magicien niveau 5 voit ses sorts de niveau 3.
"""
import json
from pathlib import Path

import pytest

from app.utils.spell_catalog import load_spell_catalog

BASE = Path(__file__).resolve().parents[1] / 'app' / 'data' / 'DND_RULES_JSON'
CASTERS = ['bard', 'cleric', 'druid', 'paladin', 'ranger', 'sorcerer', 'warlock', 'wizard']


def _load(name):
    return json.loads((BASE / name).read_text(encoding='utf-8'))


# ---------------- B1/B4 : sorts par classe ----------------

def test_spells_by_class_covers_levels_0_to_9_for_full_casters():
    by_class = {e['class_id']: e for e in _load('spells_by_class.json')}
    for class_id in CASTERS:
        levels = by_class[class_id]['levels']
        # Demi-lanceurs : pas de tours de magie par défaut (recherche §2),
        # sorts de niveau 1 à 5. Lanceurs complets/pacte : 0 à 9.
        min_level, max_level = (1, 5) if class_id in ('paladin', 'ranger') else (0, 9)
        for lvl in range(min_level, max_level + 1):
            assert levels.get(str(lvl)), f'{class_id} niveau {lvl} vide'


def test_every_spell_level_2_to_9_has_at_least_one_class():
    spells = _load('spells.json')
    orphans = [s['id'] for s in spells
               if 2 <= s['level'] <= 9 and not s['available_to']['classes']]
    assert orphans == []


def test_spells_json_and_spells_by_class_agree():
    spells = {s['id']: s for s in _load('spells.json')}
    for entry in _load('spells_by_class.json'):
        for lvl, ids in entry['levels'].items():
            for sid in ids:
                assert sid in spells, f'{sid} absent de spells.json'
                assert spells[sid]['level'] == int(lvl), f'{sid} niveau incohérent'
                assert entry['class_id'] in spells[sid]['available_to']['classes']


def test_served_catalog_wizard_level_5_sees_level_3_spells():
    """Critère B4 via le catalogue réellement servi par l'app."""
    catalog = load_spell_catalog()
    wizard_l3 = [s for s in catalog
                 if s.get('level') == 3 and 'wizard' in (s.get('classes') or s.get('available_to', {}).get('classes', []))]
    assert len(wizard_l3) >= 20, f'seulement {len(wizard_l3)} sorts de niveau 3 pour le magicien'
    wizard_l2 = [s for s in catalog
                 if s.get('level') == 2 and 'wizard' in (s.get('classes') or s.get('available_to', {}).get('classes', []))]
    assert len(wizard_l2) >= 20


# ---------------- B2 : dons généraux ----------------

def test_general_feats_catalog_and_choice_rules():
    feats = _load('general_feats.json')
    assert len(feats) >= 40
    assert all(f['feat_category'] == 'general' for f in feats)
    ids = {f['id'] for f in feats}
    assert 'ability_score_improvement' in ids and 'war_caster' in ids
    rules = _load('feat_choices_rules.json')
    general_rules = {r['feat_id'] for r in rules if r.get('feat_category') == 'general'}
    assert ids <= general_rules
    origin_rules = {r['feat_id'] for r in rules if r.get('feat_category') == 'origin'}
    assert len(origin_rules) == 13  # les dons d'origine existants sont préservés


# ---------------- B3 : progression de classes ----------------

def test_class_progression_covers_12_classes_x_20_levels():
    progression = _load('class_progression.json')
    assert len(progression['classes']) == 12
    for class_id, data in progression['classes'].items():
        assert len(data['levels']) == 20, class_id
        assert data['levels'][2]['subclass_choice'] is True, class_id
        assert data['levels'][18]['epic_boon'] is True, class_id
        assert data['hit_die'] in (6, 8, 10, 12)


def test_class_features_file_has_levels_2_to_20():
    features = _load('class_features.json')
    by_level = {}
    for f in features:
        by_level.setdefault(f['level'], 0)
        by_level[f['level']] += 1
    assert by_level[1] == 32  # l'existant niveau 1 est intact
    assert sum(v for lvl, v in by_level.items() if lvl >= 2) >= 100


def test_shared_tables_match_research_sequences():
    progression = _load('class_progression.json')
    tables = progression['shared_tables']
    assert tables['full_caster_slots'][4] == [4, 3, 2]      # niveau 5
    assert tables['full_caster_slots'][19] == [4, 3, 3, 3, 3, 2, 2, 1, 1]  # niveau 20
    assert tables['prepared_spells']['wizard'][4] == 9      # magicien niveau 5
    assert tables['proficiency_bonus_by_total_level'] == [2]*4 + [3]*4 + [4]*4 + [5]*4 + [6]*4
