# -*- coding: utf-8 -*-
"""Tests du moteur de règles D&D 2024 (lot 2) — checklist Annexe A.

Lancement : ``.venv/bin/python -m unittest tests.test_rules2024 -v``
(pytest n'est pas installé dans le venv du projet, d'où unittest.)
"""

import random
import unittest

from app.domain import rules2024 as r


class TestOrdreEtStructure(unittest.TestCase):
    """Annexe A — ordre et structure."""

    def test_douze_classes_uniquement(self):
        classes = r.load_classes()
        self.assertEqual(len(classes), 12)
        self.assertNotIn("artificer", classes)

    def test_aucune_sous_classe_avant_niveau_3(self):
        for sub in r.load_subclasses():
            self.assertEqual(sub["niveau"], 3)
        self.assertEqual(len(r.load_subclasses()), 48)

    def test_sources_tracees_partout(self):
        for loader in (r.load_classes, r.load_backgrounds, r.load_species):
            for entry in loader().values():
                self.assertIn(entry["source"], ("srd_5.2.1", "phb_2024"))
        for entry in r.load_subclasses():
            self.assertIn(entry["source"], ("srd_5.2.1", "phb_2024"))
            self.assertIsNone(entry["capacites"])
            self.assertIn("todo", entry)

    def test_points_non_verifies_jamais_inventes(self):
        backgrounds = r.load_backgrounds()
        for bg_id in ("guard", "guide"):
            self.assertEqual(backgrounds[bg_id]["competences"], [])
            self.assertIn("todo", backgrounds[bg_id])
        self.assertIsNone(backgrounds["sailor"]["outil_fr"])
        self.assertIn("todo", backgrounds["sailor"])
        wizard = r.load_classes()["wizard"]
        self.assertIsNone(wizard["sous_classe_srd"])
        self.assertIn("todo", wizard)


class TestMethodesCaracteristiques(unittest.TestCase):
    """Annexe A — caractéristiques et dérivés."""

    def test_couts_point_buy(self):
        self.assertEqual(r.POINT_BUY_COSTS[15], 9)
        self.assertEqual(r.POINT_BUY_COSTS[14], 7)
        self.assertEqual(r.POINT_BUY_COSTS[8], 0)

    def test_total_tableau_standard_vaut_27(self):
        scores = dict(zip(r.ABILITIES, r.STANDARD_ARRAY))
        self.assertEqual(r.point_buy_total(scores), 27)
        self.assertTrue(r.validate_point_buy(scores))

    def test_validate_standard_array_multiset_exact(self):
        scores = {"for": 15, "dex": 14, "con": 13, "int": 12, "sag": 10, "cha": 8}
        self.assertTrue(r.validate_standard_array(scores))
        bad = dict(scores, cha=9)
        with self.assertRaises(ValueError):
            r.validate_standard_array(bad)

    def test_validate_point_buy_plage_et_budget(self):
        too_expensive = {code: 15 for code in r.ABILITIES}
        with self.assertRaises(ValueError):
            r.validate_point_buy(too_expensive)
        out_of_range = {"for": 16, "dex": 8, "con": 8, "int": 8, "sag": 8, "cha": 8}
        with self.assertRaises(ValueError):
            r.validate_point_buy(out_of_range)

    def test_jets_4d6_garder_3(self):
        rng = random.Random(42)
        rolls = r.generate_ability_rolls(rng)
        self.assertEqual(len(rolls), 6)
        for value in rolls:
            self.assertTrue(3 <= value <= 18)
        single = r.roll_4d6_drop_lowest(random.Random(1))
        self.assertTrue(3 <= single <= 18)

    def test_modificateur_et_bonus_maitrise(self):
        self.assertEqual(r.ability_modifier(8), -1)
        self.assertEqual(r.ability_modifier(10), 0)
        self.assertEqual(r.ability_modifier(15), 2)
        self.assertEqual(r.ability_modifier(20), 5)
        self.assertEqual(r.ability_modifier(9), -1)
        self.assertEqual(r.proficiency_bonus(1), 2)
        self.assertEqual(r.proficiency_bonus(4), 2)
        self.assertEqual(r.proficiency_bonus(5), 3)
        self.assertEqual(r.proficiency_bonus(17), 6)
        self.assertEqual(r.proficiency_bonus(20), 6)


class TestAugmentationsHistorique(unittest.TestCase):
    """Annexe A — augmentations uniquement depuis l'historique."""

    BASE = {"for": 15, "dex": 14, "con": 13, "int": 12, "sag": 10, "cha": 8}

    def test_mode_2_1_valide(self):
        final = r.apply_background_increases(
            self.BASE, "acolyte",
            {"mode": "2_1", "plus2": "sag", "plus1": "int"},
        )
        self.assertEqual(final["sag"], 12)
        self.assertEqual(final["int"], 13)
        self.assertEqual(final["for"], 15)

    def test_mode_1_1_1_valide(self):
        final = r.apply_background_increases(
            self.BASE, "acolyte",
            {"mode": "1_1_1", "abilities": ["int", "sag", "cha"]},
        )
        self.assertEqual((final["int"], final["sag"], final["cha"]), (13, 11, 9))

    def test_hors_liste_refusee(self):
        with self.assertRaises(ValueError):
            r.apply_background_increases(
                self.BASE, "acolyte",
                {"mode": "2_1", "plus2": "for", "plus1": "int"},
            )

    def test_mode_1_1_1_partiel_refuse(self):
        with self.assertRaises(ValueError):
            r.apply_background_increases(
                self.BASE, "acolyte",
                {"mode": "1_1_1", "abilities": ["int", "sag"]},
            )

    def test_meme_caracteristique_deux_fois_refusee(self):
        with self.assertRaises(ValueError):
            r.apply_background_increases(
                self.BASE, "acolyte",
                {"mode": "2_1", "plus2": "sag", "plus1": "sag"},
            )

    def test_plafond_20(self):
        base = dict(self.BASE, sag=19)
        with self.assertRaises(ValueError):
            r.apply_background_increases(
                base, "acolyte",
                {"mode": "2_1", "plus2": "sag", "plus1": "int"},
            )

    def test_espece_sans_augmentation(self):
        # Les données d'espèce ne portent aucun champ d'augmentation.
        for entry in r.load_species().values():
            self.assertNotIn("augmentations", entry)
            self.assertNotIn("ability_increases", entry)


class TestComputeSheet(unittest.TestCase):
    """Annexe A — fiche calculée, PV, DD, quotas, doublons, Humain."""

    GUERRIER = {"for": 16, "dex": 13, "con": 14, "int": 10, "sag": 12, "cha": 8}

    def test_pv_guerrier_con_14(self):
        sheet = r.compute_sheet(
            "fighter", "human", "acolyte", self.GUERRIER,
            ["Athlétisme", "Perception"], bonus_skill="Survie",
        )
        self.assertEqual(sheet["pv_max"], 12)  # 10 + mod Con (+2)
        self.assertEqual(sheet["des_de_vie"], "1d10")
        self.assertEqual(sheet["bonus_maitrise"], 2)

    def test_pv_par_classe(self):
        scores = {code: 14 for code in r.ABILITIES}  # Con 14 -> +2
        expectations = {"barbarian": 14, "fighter": 12, "bard": 10, "sorcerer": 8}
        class_skills = {
            "barbarian": ["Athlétisme", "Nature"],
            "fighter": ["Athlétisme", "Perception"],
            "bard": ["Acrobaties", "Histoire", "Nature"],
            "sorcerer": ["Arcanes", "Persuasion"],
        }
        for class_id, pv in expectations.items():
            sheet = r.compute_sheet(
                class_id, "elf", "sage", scores, class_skills[class_id],
            )
            self.assertEqual(sheet["pv_max"], pv, class_id)

    def test_sauvegardes_exactement_deux_maitrisees(self):
        sheet = r.compute_sheet(
            "fighter", "human", "acolyte", self.GUERRIER,
            ["Athlétisme", "Perception"], bonus_skill="Survie",
        )
        mastered = [c for c, s in sheet["sauvegardes"].items() if s["maitrise"]]
        self.assertEqual(sorted(mastered), ["con", "for"])
        self.assertEqual(sheet["sauvegardes"]["for"]["total"], 5)  # +3 +2

    def test_dd_de_sort(self):
        scores = {"for": 8, "dex": 14, "con": 13, "int": 10, "sag": 16, "cha": 12}
        sheet = r.compute_sheet(
            "cleric", "elf", "acolyte", scores, ["Histoire", "Religion"],
        )
        # DD = 8 + maîtrise 2 + mod Sag (+3) = 13 ; attaque = 2 + 3 = 5
        self.assertEqual(sheet["incantation"]["dd"], 13)
        self.assertEqual(sheet["incantation"]["attaque"], 5)

    def test_quotas_paladin_niveau_1(self):
        scores = {"for": 16, "dex": 10, "con": 14, "int": 8, "sag": 12, "cha": 14}
        sheet = r.compute_sheet(
            "paladin", "human", "soldier", scores,
            ["Athlétisme", "Persuasion"], bonus_skill="Survie",
        )
        quotas = sheet["incantation"]["quotas"]
        self.assertEqual(quotas["sorts_prepares_niv1"], 2)
        self.assertEqual(quotas["emplacements_niv1"], 2)
        self.assertEqual(quotas["sorts_mineurs_niv1"], 0)

    def test_quotas_rodeur_et_marche_du_chasseur_hors_quota(self):
        scores = {"for": 14, "dex": 16, "con": 13, "int": 10, "sag": 14, "cha": 8}
        sheet = r.compute_sheet(
            "ranger", "elf", "sage", scores,
            ["Discrétion", "Perception", "Survie"],
        )
        quotas = sheet["incantation"]["quotas"]
        self.assertEqual(quotas["sorts_prepares_niv1"], 2)
        self.assertEqual(quotas["emplacements_niv1"], 2)
        self.assertEqual(quotas["sorts_toujours_prepares"], ["Marque du chasseur"])

    def test_quotas_occultiste_pacte(self):
        scores = {"for": 8, "dex": 14, "con": 13, "int": 10, "sag": 12, "cha": 16}
        sheet = r.compute_sheet(
            "warlock", "tiefling", "sage", scores, ["Arcanes", "Histoire"],
            lineage="Infernale",
        )
        quotas = sheet["incantation"]["quotas"]
        self.assertEqual(quotas["emplacements_niv1"], 1)
        self.assertEqual(quotas["type_emplacements"], "pacte")

    def test_magicien_grimoire(self):
        scores = {"for": 8, "dex": 14, "con": 13, "int": 16, "sag": 12, "cha": 10}
        sheet = r.compute_sheet(
            "wizard", "gnome", "sage", scores, ["Arcanes", "Histoire"],
            lineage="Gnome des roches",
        )
        quotas = sheet["incantation"]["quotas"]
        self.assertEqual(quotas["grimoire_taille"], 6)
        self.assertEqual(quotas["sorts_prepares_niv1"], 4)
        self.assertEqual(quotas["regime_echange"], "grimoire")

    def test_doublon_competence_sans_double_bonus(self):
        # Acolyte impose Perspicacité ; le Guerrier la choisit aussi.
        sheet = r.compute_sheet(
            "fighter", "human", "acolyte", self.GUERRIER,
            ["Athlétisme", "Perspicacité"], bonus_skill="Survie",
        )
        skill = sheet["competences"]["Perspicacité"]
        self.assertTrue(skill["maitrise"])
        # mod Sag (+1) + maîtrise (+2), une seule fois
        self.assertEqual(skill["total"], 3)
        self.assertTrue(any("Doublon" in line for line in sheet["trace"]))

    def test_humain_competence_bonus(self):
        sheet = r.compute_sheet(
            "fighter", "human", "acolyte", self.GUERRIER,
            ["Athlétisme", "Perception"], bonus_skill="Survie",
        )
        self.assertTrue(sheet["competences"]["Survie"]["maitrise"])
        human = r.load_species()["human"]
        self.assertTrue(human["competence_bonus"])
        self.assertTrue(human["don_origine_supplementaire"])

    def test_bonus_skill_refuse_pour_non_humain(self):
        with self.assertRaises(ValueError):
            r.compute_sheet(
                "fighter", "elf", "acolyte", self.GUERRIER,
                ["Athlétisme", "Perception"], bonus_skill="Survie",
            )

    def test_nombre_competences_classe_exact(self):
        with self.assertRaises(ValueError):
            r.compute_sheet(
                "fighter", "human", "acolyte", self.GUERRIER,
                ["Athlétisme"], bonus_skill="Survie",
            )
        with self.assertRaises(ValueError):
            r.compute_sheet(
                "fighter", "human", "acolyte", self.GUERRIER,
                ["Athlétisme", "Cuisine"], bonus_skill="Survie",
            )

    def test_especes_vitesses_et_visions(self):
        species = r.load_species()
        self.assertEqual(species["goliath"]["vitesse_pi"], 35)
        self.assertEqual(species["dwarf"]["vision_dans_le_noir_pi"], 120)
        self.assertEqual(species["orc"]["vision_dans_le_noir_pi"], 120)
        self.assertEqual(species["halfling"]["vitesse_pi"], 30)
        self.assertEqual(species["gnome"]["vitesse_pi"], 30)

    def test_lignees_obligatoires_presentes(self):
        species = r.load_species()
        for species_id in ("elf", "gnome", "dragonborn", "tiefling", "goliath"):
            self.assertIsNotNone(species[species_id]["lignee"], species_id)

    def test_ca_sans_armure_barbare_et_moine(self):
        scores = {"for": 16, "dex": 14, "con": 16, "int": 8, "sag": 14, "cha": 10}
        barb = r.compute_sheet(
            "barbarian", "orc", "soldier", scores, ["Athlétisme", "Nature"],
        )
        self.assertEqual(barb["ca_sans_armure"], 10 + 2 + 3)
        monk = r.compute_sheet(
            "monk", "orc", "soldier", scores, ["Acrobaties", "Athlétisme"],
        )
        self.assertEqual(monk["ca_sans_armure"], 10 + 2 + 2)

    def test_maitrises_armes_niveau_1(self):
        classes = r.load_classes()
        expected = {"barbarian": 2, "fighter": 3, "paladin": 2, "ranger": 2, "rogue": 2}
        for class_id, count in expected.items():
            self.assertEqual(classes[class_id]["maitrise_armes_niv1"], count)
            self.assertTrue(classes[class_id]["a_verifier"])
        for class_id in ("bard", "cleric", "wizard"):
            self.assertEqual(classes[class_id]["maitrise_armes_niv1"], 0)

    def test_trace_presente(self):
        sheet = r.compute_sheet(
            "fighter", "human", "acolyte", self.GUERRIER,
            ["Athlétisme", "Perception"], bonus_skill="Survie",
        )
        self.assertTrue(len(sheet["trace"]) >= 8)
        self.assertTrue(all(isinstance(line, str) for line in sheet["trace"]))


if __name__ == "__main__":
    unittest.main()
