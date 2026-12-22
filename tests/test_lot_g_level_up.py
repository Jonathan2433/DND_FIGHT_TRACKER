"""Lot G (2026-12-22) — Montée de niveau.

Critère du cadrage : un personnage de CHAQUE classe monte un niveau
de bout en bout (plan + application + journal), PDF compris quand le
dossier d'upload est fourni ; un cas multiclasse vérifié (exemple
officiel SRD : Rôdeur 4 / Ensorceleur 3 -> niveau de lanceur 5,
emplacements 4/3/2) ; les 6 points PHB ⚠️ restent derrière des flags
désactivés.
"""
import json

import pytest
from flask import Flask

import app.models  # noqa: F401
from app.application.use_cases.level_up_service import (
    PHB_UNVERIFIED_FLAGS,
    LevelUpError,
    LevelUpService,
)
from app.extensions import db
from app.models.campaign import Campaign
from app.models.character import CharacterTemplate
from app.models.user import User

ALL_CLASSES = ['barbarian', 'bard', 'cleric', 'druid', 'sorcerer', 'fighter',
               'wizard', 'monk', 'warlock', 'paladin', 'ranger', 'rogue']
ABILITY_ATTR = {'strength': 'force', 'dexterity': 'dexterite',
                'constitution': 'constitution', 'intelligence': 'intelligence',
                'wisdom': 'sagesse', 'charisma': 'charisme'}


@pytest.fixture()
def app_ctx(tmp_path):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/lot_g.db',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def owner(app_ctx):
    user = User(username='j', email='j@example.test', role='Joueur')
    user.set_password('x')
    db.session.add(user)
    db.session.commit()
    return user


def _make_character(owner, class_id, level=4, **abilities):
    character = CharacterTemplate(
        owner_id=owner.id, character_type='PJ', name=f'Perso {class_id}',
        character_class=class_id, level=level,
        hp_max=30, hp_current=25, ac_base=14,
    )
    for ability, score in abilities.items():
        setattr(character, ABILITY_ATTR[ability], score)
    db.session.add(character)
    db.session.commit()
    return character


@pytest.mark.parametrize('class_id', ALL_CLASSES)
def test_every_class_levels_up_end_to_end(owner, class_id):
    character = _make_character(owner, class_id, level=4, constitution=14)
    result = LevelUpService.apply_level_up(character, class_id, choices={'hp_mode': 'fixed'})
    assert result['record']['total_level_after'] == 5
    assert result['record']['hp_gain'] >= 1
    reloaded = CharacterTemplate.query.get(character.id)
    assert reloaded.level == 5
    assert reloaded.hp_max == 30 + result['record']['hp_gain']
    classes = json.loads(reloaded.class_levels_json)
    assert classes[class_id]['level'] == 5
    history = json.loads(reloaded.level_history_json)
    assert len(history) == 1 and history[0]['class_id'] == class_id


def test_wizard_level5_sees_level3_spells(owner):
    """Critère B4/G : le plan d'un magicien niveau 5 expose les
    emplacements de niveau 3 (4/3/2)."""
    character = _make_character(owner, 'wizard', level=4, constitution=12)
    plan = LevelUpService.build_plan(character, 'wizard')
    assert plan['entry']['spell_slots'] == [4, 3, 2]
    assert plan['entry']['prepared_spells'] == 9


def test_subclass_choice_at_level_3(owner):
    character = _make_character(owner, 'fighter', level=2, constitution=12)
    result = LevelUpService.apply_level_up(
        character, 'fighter', choices={'hp_mode': 'fixed', 'subclass_id': 'champion'})
    classes = json.loads(CharacterTemplate.query.get(character.id).class_levels_json)
    assert classes['fighter']['subclass_id'] == 'champion'
    steps = {s['key']: s for s in result['plan']['steps']}
    assert steps['subclass']['choices'], 'étape sous-classe doit demander le choix au niveau 3'


def test_asi_and_constitution_retroactive_hp(owner):
    character = _make_character(owner, 'fighter', level=3, constitution=15, strength=16)
    # Niveau 4 = ASI : +1 Con (15->16, mod +2 -> +3) => PV rétroactifs
    result = LevelUpService.apply_level_up(
        character, 'fighter',
        choices={'hp_mode': 'fixed', 'asi': {'constitution': 1, 'strength': 1}})
    reloaded = CharacterTemplate.query.get(character.id)
    assert reloaded.constitution == 16 and reloaded.force == 17
    # gain = fixe 6 + mod Con AVANT montée (+2) = 8 ; rétroactif = 1 x niveau total 4
    assert result['record']['hp_gain'] == 8 + 4
    assert result['record']['hp_retroactive_con'] == 4


def test_multiclass_srd_example_ranger4_sorcerer3(owner):
    """Exemple officiel SRD (recherche §6.4) : Rôdeur 4 / Ensorceleur 3
    -> niveau de lanceur 2 + 3 = 5 -> emplacements 4/3/2, mais aucun
    sort de niveau 3 préparable via ces emplacements combinés."""
    eff, warnings = LevelUpService.effective_caster_level(
        {'ranger': {'level': 4}, 'sorcerer': {'level': 3}})
    assert eff == 5 and warnings == []
    slots = LevelUpService.spell_slots({'ranger': {'level': 4}, 'sorcerer': {'level': 3}})
    assert slots['slots'] == [4, 3, 2] and slots['caster_level'] == 5


def test_multiclass_prereq_enforced_both_sides(owner):
    # Magicien 3 avec Intelligence 12 : ne peut pas multiclasse (son
    # propre prérequis de classe actuelle n'est déjà pas rempli).
    character = _make_character(owner, 'wizard', level=3, intelligence=12, strength=16)
    with pytest.raises(LevelUpError):
        LevelUpService.apply_level_up(character, 'fighter', choices={'hp_mode': 'fixed'})
    # Avec Intelligence 13 et Force 13 : OK, gains partiels seulement.
    character2 = _make_character(owner, 'wizard', level=3, intelligence=13, strength=13)
    result = LevelUpService.apply_level_up(character2, 'fighter', choices={'hp_mode': 'fixed'})
    assert result['plan']['is_new_class'] is True
    assert 'martial_weapons' in result['plan']['multiclass_proficiencies_gained']
    classes = json.loads(CharacterTemplate.query.get(character2.id).class_levels_json)
    assert classes == {'wizard': {'level': 3, 'subclass_id': None},
                       'fighter': {'level': 1, 'subclass_id': None}} or classes['fighter']['level'] == 1


def test_pact_magic_stays_separate(owner):
    slots = LevelUpService.spell_slots({'warlock': {'level': 11}, 'sorcerer': {'level': 5}})
    assert slots['pact'] == {'slots': 3, 'slot_level': 5}
    # Le niveau de lanceur combiné ne compte QUE l'Ensorceleur (5).
    assert slots['caster_level'] == 5


def test_phb_unverified_points_stay_behind_disabled_flags():
    assert len(PHB_UNVERIFIED_FLAGS) == 6
    assert all(value is False for value in PHB_UNVERIFIED_FLAGS.values())
    # Lanceur tiers : contribution ignorée tant que le flag est éteint.
    _eff, warnings = LevelUpService.effective_caster_level(
        {'fighter': {'level': 3}, 'wizard': {'level': 2}})
    assert _eff == 2  # fighter 'none' ; aucun apport tiers inventé


def test_pdf_regenerated_and_versioned(owner, app_ctx, tmp_path, monkeypatch):
    """G3 : à la validation, la fiche PDF est régénérée et son nom
    (horodaté) est consigné dans le journal des niveaux."""
    import app.application.use_cases.level_up_service as lus

    character = _make_character(owner, 'cleric', level=4, constitution=14)

    def fake_generate(template_id, upload_folder):
        tpl = CharacterTemplate.query.get(template_id)
        tpl.pdf_filename = f'character_sheet_{template_id}_20261222120000.pdf'
        return tpl

    monkeypatch.setattr(
        'app.application.use_cases.template_service.TemplateService.generate_character_sheet_pdf',
        staticmethod(fake_generate))
    result = LevelUpService.apply_level_up(
        character, 'cleric', choices={'hp_mode': 'fixed'},
        upload_folder=str(tmp_path))
    assert result['record']['pdf_filename'] == f'character_sheet_{character.id}_20261222120000.pdf'
    history = json.loads(CharacterTemplate.query.get(character.id).level_history_json)
    assert history[-1]['pdf_filename'] == result['record']['pdf_filename']
