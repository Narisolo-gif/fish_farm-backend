"""Agrégats du contexte d'élevage (service IA) : fonctions pures, sans base.

`python manage.py test apps.grossissement.tests.test_agregats`
"""
import unittest
from datetime import date, datetime, timedelta, timezone as tz
from decimal import Decimal as D

from apps.grossissement.agregats import (
    FENETRE_CONTEXTE_JOURS,
    agregat_alimentation,
    agregat_bassin,
    agregat_eau,
    agregat_mortalite_pertes,
    periode_contexte,
    statistiques,
    tendance_croissance,
)
from apps.grossissement.calculs import MesureEau


LOCAL = tz(timedelta(hours=3))
PERIODE = (date(2026, 11, 20), date(2026, 11, 26))


def _mesure(jour, heure, oxygene, temperature, **azote):
    return MesureEau(
        datetime(2026, 11, jour, heure, tzinfo=LOCAL), D(oxygene), D(temperature),
        **{cle: D(valeur) for cle, valeur in azote.items()},
    )


class PeriodeTests(unittest.TestCase):
    def test_sept_jours_coupes_a_la_mise_en_place(self):
        self.assertEqual(FENETRE_CONTEXTE_JOURS, 7)
        self.assertEqual(periode_contexte(date(2026, 1, 1), date(2026, 11, 26)), PERIODE)
        self.assertEqual(
            periode_contexte(date(2026, 11, 24), date(2026, 11, 26)),
            (date(2026, 11, 24), date(2026, 11, 26)),
        )

    def test_statistiques(self):
        self.assertEqual(
            statistiques([D("6"), None, D("4.5"), D("5")]),
            {"min": D("4.5"), "moyenne": D("5.17"), "max": D("6"), "nombre": 3},
        )
        self.assertEqual(statistiques([]), {"min": None, "moyenne": None, "max": None, "nombre": 0})


class BassinTests(unittest.TestCase):
    def test_occupation_et_especes(self):
        bassin = agregat_bassin(
            reference="G1", categorie="GROSSISSEMENT", capacite_poissons=2000,
            effectifs_par_espece={"CARPE": 950, "TILAPIA": 300, "AUTRE": 0},
            autres_lots=[{"code": "GR-2", "espece": "TILAPIA", "id": 9}],
        )
        self.assertEqual(bassin["effectif_vivant_total"], 1250)
        self.assertEqual(bassin["taux_occupation_pct"], D("62.50"))
        self.assertEqual(bassin["especes_presentes"], ["CARPE", "TILAPIA"])
        self.assertTrue(bassin["bassin_mixte"])
        self.assertEqual(bassin["autres_lots"], [{"code": "GR-2", "espece": "TILAPIA"}])

    def test_capacite_nulle(self):
        bassin = agregat_bassin(
            reference="G1", categorie="GROSSISSEMENT", capacite_poissons=0,
            effectifs_par_espece={}, autres_lots=[],
        )
        self.assertIsNone(bassin["taux_occupation_pct"])
        self.assertFalse(bassin["bassin_mixte"])


class EauTests(unittest.TestCase):
    def test_agregats_et_derniere_mesure(self):
        mesures = [
            _mesure(24, 5, "3.5", "26"),
            _mesure(24, 15, "8", "31"),
            _mesure(25, 6, "2.8", "27"),
            _mesure(26, 9, "5", "28", ph="9", ammoniac="0.25", nitrite="0.05", nitrate="3"),
        ]
        eau = agregat_eau(mesures, PERIODE)
        self.assertEqual((eau["date_debut"], eau["date_fin"], eau["nombre_mesures"]), (*PERIODE, 4))
        self.assertEqual(
            eau["oxygene_mg_l"], {"min": D("2.8"), "moyenne": D("4.83"), "max": D("8"), "nombre": 4}
        )
        self.assertEqual(eau["temperature_eau_c"]["max"], D("31"))
        self.assertEqual(eau["oxygene_aube_min"], {
            "valeur_mg_l": D("2.8"),
            "date_heure_mesure": datetime(2026, 11, 25, 6, tzinfo=LOCAL),
            "nombre_mesures_aube": 2,
        })
        self.assertEqual(eau["derniere_mesure"], {
            "date_heure_mesure": datetime(2026, 11, 26, 9, tzinfo=LOCAL),
            "ph": D("9"),
            "ammoniac_mg_l": D("0.25"),
            "ammoniac_toxique_estime_mg_l": D("0.1029"),
            "nitrite_mg_l": D("0.05"),
            "nitrate_mg_l": D("3"),
        })

    def test_sans_mesure_tout_est_null(self):
        eau = agregat_eau([], PERIODE)
        self.assertEqual(eau["nombre_mesures"], 0)
        self.assertIsNone(eau["oxygene_mg_l"]["moyenne"])
        self.assertEqual(eau["oxygene_aube_min"]["nombre_mesures_aube"], 0)
        self.assertIsNone(eau["oxygene_aube_min"]["valeur_mg_l"])
        self.assertIsNone(eau["derniere_mesure"])

    def test_ph_absent_pas_d_estimation_du_nh3(self):
        eau = agregat_eau([_mesure(26, 9, "5", "28", ammoniac="0.25")], PERIODE)
        self.assertIsNone(eau["derniere_mesure"]["ammoniac_toxique_estime_mg_l"])


class AlimentationTests(unittest.TestCase):
    def test_totaux_et_moyenne_par_jour_nourri(self):
        distributions = [
            (date(2026, 11, 24), "CROISSANCE", D("10")),
            (date(2026, 11, 24), "CROISSANCE", D("5")),
            (date(2026, 11, 26), "FINITION", D("12.5")),
        ]
        alimentation = agregat_alimentation(distributions, PERIODE, bassin_mixte=False)
        self.assertEqual(alimentation["types_provende"], ["CROISSANCE", "FINITION"])
        self.assertEqual(alimentation["quantite_totale_kg"], D("27.5"))
        self.assertEqual((alimentation["nombre_distributions"], alimentation["jours_nourris"]), (3, 2))
        self.assertEqual(alimentation["moyenne_kg_par_jour_nourri"], D("13.75"))
        self.assertEqual(alimentation["perimetre"], "BASSIN")

    def test_aucune_distribution_null_et_pas_zero(self):
        alimentation = agregat_alimentation([], PERIODE, bassin_mixte=True)
        self.assertIsNone(alimentation["quantite_totale_kg"])
        self.assertIsNone(alimentation["moyenne_kg_par_jour_nourri"])
        self.assertEqual((alimentation["jours_nourris"], alimentation["types_provende"]), (0, []))
        self.assertTrue(alimentation["bassin_mixte"])


class MortalitePertesTests(unittest.TestCase):
    def test_totaux_du_registre_et_repartition(self):
        bloc = agregat_mortalite_pertes(
            morts_par_jour={date(2026, 11, 24): 12, date(2026, 11, 26): 8},
            pertes_par_jour={date(2026, 11, 25): 3},
            causes=[("Maladie", 5), ("Manque d'oxygène", 9), ("Maladie", 4)],
            categories=[("Prédation", 3)],
            periode=PERIODE,
        )
        self.assertEqual((bloc["date_debut"], bloc["date_fin"]), PERIODE)
        self.assertEqual(bloc["morts"], {
            "total": 20,
            "jours_avec_saisie": 2,
            "par_cause": [
                {"libelle": "Maladie", "quantite": 9},
                {"libelle": "Manque d'oxygène", "quantite": 9},
            ],
            "sans_cause": 2,  # mouvement du registre sans événement
        })
        self.assertEqual(bloc["pertes"], {
            "total": 3,
            "jours_avec_saisie": 1,
            "par_categorie": [{"libelle": "Prédation", "quantite": 3}],
            "sans_categorie": 0,
        })

    def test_aucune_saisie_inconnu_et_pas_zero(self):
        bloc = agregat_mortalite_pertes(
            morts_par_jour={}, pertes_par_jour={}, causes=[], categories=[], periode=PERIODE,
        )
        self.assertEqual(
            bloc["morts"], {"total": None, "jours_avec_saisie": 0, "par_cause": [], "sans_cause": None}
        )
        self.assertIsNone(bloc["pertes"]["total"])


class TendanceTests(unittest.TestCase):
    def test_trois_derniers_points(self):
        series = [
            {"date": date(2026, 1, 31) + timedelta(days=15 * i), "jour_de_cycle": 30 + 15 * i,
             "poids_moyen": D(40 + 10 * i), "gmq_periode": D("0.6"), "pesee_id": i,
             "biomasse_kg": D("1")}
            for i in range(5)
        ]
        tendance = tendance_croissance(series)
        self.assertEqual(tendance["nombre_pesees_valides"], 5)
        self.assertEqual([p["poids_moyen_g"] for p in tendance["points"]], [D(60), D(70), D(80)])
        self.assertEqual(set(tendance["points"][0]), {"date", "jour_de_cycle", "poids_moyen_g", "gmq_periode"})
        self.assertEqual(tendance["date_debut"], date(2026, 3, 2))

    def test_sans_pesee(self):
        self.assertEqual(
            tendance_croissance([]),
            {"date_debut": None, "date_fin": None, "nombre_pesees_valides": 0, "points": []},
        )
