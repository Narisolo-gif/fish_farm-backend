"""Alertes sur la qualité de l'eau : règles pures (sans base).

Seuils de la carpe en grossissement (document validé par l'exploitant) :
oxygène attention < 4, critique < 2 mg/L ; chaleur ≥ 30 / ≥ 33 °C ;
froid < 18 / < 12 °C. Tilapia : froid < 20 / < 16 °C.

`python manage.py test apps.grossissement.tests.test_alertes_eau`
"""
import unittest
from datetime import datetime, timedelta, timezone as tz
from decimal import Decimal as D

from apps.grossissement.alertes import CATALOGUE, CLES_ALERTE
from apps.grossissement.calculs import (
    MesureEau,
    age_heures,
    alerte_ammoniac_toxique,
    ammoniac_toxique,
    alerte_oxygene,
    alertes_azote,
    alertes_temperature,
    moment_mesure,
    part_nh3,
)
from apps.monitoring.seuils import Seuil


LOCAL = tz(timedelta(hours=3))  # Indian/Antananarivo


def _quand(jour, heure, minute=0):
    return datetime(2026, 11, jour, heure, minute, tzinfo=LOCAL)


def _mesure(jour, heure, oxygene="6", temperature="27", minute=0):
    return MesureEau(_quand(jour, heure, minute), D(oxygene), D(temperature))


def _seuils(regle, comparaisons):
    return {
        niveau: Seuil(
            regle=regle, niveau=niveau, comparaison=comparaison, valeur=D(valeur),
            statut="PROVISOIRE", source=f"Source {regle}",
        )
        for niveau, (comparaison, valeur) in comparaisons.items()
    }


OXYGENE_CARPE = _seuils("OXYGENE", {"attention": ("LT", "4"), "critique": ("LT", "2")})
CHALEUR_CARPE = _seuils("TEMPERATURE_HAUTE", {"attention": ("GE", "30"), "critique": ("GE", "33")})
FROID_CARPE = _seuils("TEMPERATURE_BASSE", {"attention": ("LT", "18"), "critique": ("LT", "12")})
FROID_TILAPIA = _seuils("TEMPERATURE_BASSE", {"attention": ("LT", "20"), "critique": ("LT", "16")})
CONTEXTE = {"instant_reference": _quand(26, 8), "groupe": "CARPE", "stade": "GROSSISSEMENT"}


def _oxygene(*mesures):
    return alerte_oxygene(list(mesures), OXYGENE_CARPE, **CONTEXTE)


def _temperature(*mesures, froid=FROID_CARPE):
    return alertes_temperature(list(mesures), CHALEUR_CARPE, froid, **CONTEXTE)


class MomentEtAgeTests(unittest.TestCase):
    def test_moments_aux_bornes(self):
        self.assertEqual(moment_mesure(_quand(26, 3, 59)), "AUTRE")
        self.assertEqual(moment_mesure(_quand(26, 4)), "AUBE")
        self.assertEqual(moment_mesure(_quand(26, 7)), "AUBE")
        self.assertEqual(moment_mesure(_quand(26, 7, 1)), "AUTRE")
        self.assertEqual(moment_mesure(_quand(26, 12)), "APRES_MIDI")
        self.assertEqual(moment_mesure(_quand(26, 17, 59)), "APRES_MIDI")
        self.assertEqual(moment_mesure(_quand(26, 18)), "AUTRE")

    def test_age_en_heures(self):
        self.assertEqual(age_heures(_quand(26, 5, 30), _quand(26, 8)), D("2.5"))
        self.assertEqual(age_heures(_quand(26, 9), _quand(26, 8)), D("0.0"))


class OxygeneTests(unittest.TestCase):
    def test_aube_critique(self):
        (alerte,) = _oxygene(_mesure(26, 5, oxygene="1.8", minute=40))
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual(alerte["code"], "OXYGENE_BAS")
        self.assertEqual(alerte["niveau"], "critique")
        self.assertEqual(
            alerte["message"],
            "Oxygène dissous mesuré à 1,8 mg/L à l'aube le 2026-11-26 à 05:40, "
            "sous le seuil critique de 2 mg/L.",
        )
        self.assertEqual(
            alerte["seuil"],
            {"valeur": D("2"), "unite": "mg/L", "statut": "PROVISOIRE", "source": "Source OXYGENE"},
        )
        self.assertEqual(alerte["valeurs"], {
            "valeur_mg_l": D("1.8"),
            "date_heure_mesure": _quand(26, 5, 40),
            "moment": "AUBE",
            "age_heures": D("2.3"),
            "groupe_especes": "CARPE",
            "stade": "GROSSISSEMENT",
            "niveau_releve": False,
        })
        self.assertEqual(tuple(alerte["valeurs"]), CATALOGUE["OXYGENE_BAS"].valeurs)

    def test_aube_attention_et_bornes(self):
        (alerte,) = _oxygene(_mesure(26, 5, oxygene="3.5"))
        self.assertEqual(alerte["niveau"], "attention")
        # Strictement inférieur : 4 mg/L pile ne déclenche pas, 2 pile est « attention ».
        self.assertEqual(_oxygene(_mesure(26, 5, oxygene="4")), [])
        self.assertEqual(_oxygene(_mesure(26, 5, oxygene="2"))[0]["niveau"], "attention")

    def test_apres_midi_sous_attention_releve_a_critique(self):
        (alerte,) = _oxygene(_mesure(26, 15, oxygene="3.5"))
        self.assertEqual(alerte["niveau"], "critique")
        self.assertTrue(alerte["valeurs"]["niveau_releve"])
        # Le seuil indiqué reste celui qui a été franchi (attention).
        self.assertEqual(alerte["seuil"]["valeur"], D("4"))
        self.assertIn("Niveau relevé à critique", alerte["message"])

    def test_autre_heure_comparee_directement(self):
        (alerte,) = _oxygene(_mesure(26, 9, oxygene="3.5"))
        self.assertEqual((alerte["niveau"], alerte["valeurs"]["niveau_releve"]), ("attention", False))

    def test_mesure_normale_n_efface_pas_l_alerte_de_l_aube(self):
        alertes = _oxygene(_mesure(26, 5, oxygene="3"), _mesure(26, 15, oxygene="7"))
        self.assertEqual(len(alertes), 1)
        self.assertEqual(alertes[0]["valeurs"]["moment"], "AUBE")
        self.assertEqual(alertes[0]["niveau"], "attention")

    def test_aube_de_la_veille_ignoree(self):
        self.assertEqual(_oxygene(_mesure(25, 5, oxygene="1"), _mesure(26, 15, oxygene="7")), [])

    def test_la_plus_grave_l_emporte(self):
        (alerte,) = _oxygene(_mesure(26, 5, oxygene="3.5"), _mesure(26, 15, oxygene="1.5"))
        self.assertEqual((alerte["niveau"], alerte["valeurs"]["moment"]), ("critique", "APRES_MIDI"))

    def test_rien_sans_mesure_ni_seuil(self):
        self.assertEqual(_oxygene(), [])
        self.assertEqual(alerte_oxygene([_mesure(26, 5, oxygene="1")], {}, **CONTEXTE), [])


class TemperatureTests(unittest.TestCase):
    def test_chaleur_attention(self):
        (alerte,) = _temperature(_mesure(26, 15, temperature="31"))
        self.assertEqual((alerte["code"], alerte["niveau"]), ("TEMPERATURE_ELEVEE", "attention"))
        self.assertEqual(
            alerte["message"],
            "Température de l'eau mesurée à 31 °C l'après-midi le 2026-11-26 à 15:00, "
            "seuil d'attention : ≥ 30 °C.",
        )
        self.assertFalse(alerte["valeurs"]["a_confirmer"])
        self.assertEqual(alerte["seuil"]["unite"], "°C")

    def test_chaleur_critique_de_l_apres_midi_a_confirmer(self):
        (alerte,) = _temperature(_mesure(26, 15, temperature="34"))
        self.assertEqual(alerte["niveau"], "attention")
        self.assertTrue(alerte["valeurs"]["a_confirmer"])
        self.assertEqual(alerte["seuil"]["valeur"], D("30"))
        self.assertIn("à confirmer", alerte["message"])

    def test_chaleur_critique_confirmee(self):
        # Par une mesure du matin…
        self.assertEqual(_temperature(_mesure(26, 10, temperature="34"))[0]["niveau"], "critique")
        # … ou par la mesure précédente, elle aussi critique.
        (alerte,) = _temperature(
            _mesure(25, 16, temperature="33.5"), _mesure(26, 15, temperature="34")
        )
        self.assertEqual((alerte["niveau"], alerte["valeurs"]["a_confirmer"]), ("critique", False))
        self.assertEqual(alerte["seuil"]["valeur"], D("33"))
        # Une précédente seulement « attention » ne confirme pas.
        (alerte,) = _temperature(_mesure(25, 16, temperature="31"), _mesure(26, 15, temperature="34"))
        self.assertTrue(alerte["valeurs"]["a_confirmer"])

    def test_froid_a_toute_heure(self):
        (alerte,) = _temperature(_mesure(26, 15, temperature="15"), froid=FROID_TILAPIA)
        self.assertEqual((alerte["code"], alerte["niveau"]), ("TEMPERATURE_BASSE", "critique"))
        self.assertFalse(alerte["valeurs"]["a_confirmer"])
        self.assertEqual(_temperature(_mesure(26, 6, temperature="17"))[0]["niveau"], "attention")

    def test_temperature_normale_ou_sans_mesure(self):
        self.assertEqual(_temperature(_mesure(26, 15, temperature="27")), [])
        self.assertEqual(_temperature(), [])


AZOTE = {
    "AMMONIAC": _seuils("AMMONIAC", {"attention": ("GT", "0"), "critique": ("GT", "0.25")}),
    "NITRITE": _seuils("NITRITE", {"attention": ("GT", "0"), "critique": ("GT", "0.25")}),
    "NITRATE": _seuils("NITRATE", {"attention": ("GE", "20"), "critique": ("GE", "100")}),
}


def _azote(*mesures, seuils=AZOTE):
    return alertes_azote(list(mesures), seuils, **CONTEXTE)


def _eau(jour, heure, ammoniac="0", nitrite="0", nitrate="0"):
    return MesureEau(
        _quand(jour, heure), D("6"), D("27"),
        ammoniac=None if ammoniac is None else D(ammoniac),
        nitrite=None if nitrite is None else D(nitrite),
        nitrate=None if nitrate is None else D(nitrate),
    )


class AzoteTests(unittest.TestCase):
    def test_zero_aucune_alerte(self):
        self.assertEqual(_azote(_eau(26, 6)), [])
        self.assertEqual(_azote(), [])

    def test_ammoniac_et_nitrite_bornes(self):
        cas = (("0.01", "attention"), ("0.25", "attention"), ("0.26", "critique"), ("1", "critique"))
        for valeur, niveau in cas:
            with self.subTest(valeur=valeur):
                (ammoniac,) = _azote(_eau(26, 6, ammoniac=valeur))
                self.assertEqual((ammoniac["code"], ammoniac["niveau"]), ("AMMONIAC_ELEVE", niveau))
                (nitrite,) = _azote(_eau(26, 6, nitrite=valeur))
                self.assertEqual((nitrite["code"], nitrite["niveau"]), ("NITRITE_ELEVE", niveau))

    def test_nitrate_bornes(self):
        self.assertEqual(_azote(_eau(26, 6, nitrate="19.99")), [])
        self.assertEqual(_azote(_eau(26, 6, nitrate="20"))[0]["niveau"], "attention")
        self.assertEqual(_azote(_eau(26, 6, nitrate="100"))[0]["niveau"], "critique")

    def test_format_et_message(self):
        (alerte,) = _azote(_eau(26, 6, nitrite="0.5"))
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual(tuple(alerte["valeurs"]), CATALOGUE["NITRITE_ELEVE"].valeurs)
        self.assertEqual(alerte["valeurs"]["valeur_mg_l"], D("0.5"))
        self.assertEqual(alerte["valeurs"]["moment"], "AUBE")
        self.assertEqual(alerte["valeurs"]["age_heures"], D("2.0"))
        self.assertEqual(
            alerte["seuil"],
            {"valeur": D("0.25"), "unite": "mg/L", "statut": "PROVISOIRE", "source": "Source NITRITE"},
        )
        self.assertEqual(
            alerte["message"],
            "Nitrite mesuré à 0,5 mg/L à l'aube le 2026-11-26 à 06:00, seuil critique : > 0,25 mg/L.",
        )

    def test_une_alerte_par_compose_sur_la_derniere_mesure(self):
        alertes = _azote(_eau(25, 8, nitrate="150"), _eau(26, 6, ammoniac="0.1", nitrite="0.3"))
        self.assertEqual(
            [(a["code"], a["niveau"]) for a in alertes],
            [("AMMONIAC_ELEVE", "attention"), ("NITRITE_ELEVE", "critique")],
        )

    def test_valeur_absente_ou_seuil_absent_non_juges(self):
        self.assertEqual(_azote(_eau(26, 6, ammoniac=None, nitrite="0.1"), seuils={}), [])
        (alerte,) = _azote(_eau(26, 6, ammoniac=None, nitrite="0.1"))
        self.assertEqual(alerte["code"], "NITRITE_ELEVE")


NH3 = _seuils("AMMONIAC_TOXIQUE", {"attention": ("GE", "0.02"), "critique": ("GE", "0.05")})


def _toxique(ammoniac, ph, temperature, heure=15):
    mesure = MesureEau(
        _quand(26, heure), D("6"), None if temperature is None else D(temperature),
        ammoniac=None if ammoniac is None else D(ammoniac),
        ph=None if ph is None else D(ph),
    )
    return alerte_ammoniac_toxique([mesure], NH3, **CONTEXTE)


class AmmoniacToxiqueTests(unittest.TestCase):
    def test_part_toxique_selon_ph_et_temperature_de_l_eau(self):
        # Tables d'Emerson (1975) : pH 8 → 3,8 % à 20 °C, 7,4 % à 30 °C ; pH 9, 28 °C → 41 %.
        for ph, temperature, attendu in ((7, 28, 0.69), (8, 20, 3.81), (8, 30, 7.43), (9, 28, 41.16)):
            with self.subTest(ph=ph, temperature=temperature):
                self.assertAlmostEqual(part_nh3(ph, temperature) * 100, attendu, places=2)
        self.assertEqual(ammoniac_toxique(D("0.25"), D("9"), D("28")), D("0.1029"))
        self.assertIsNone(ammoniac_toxique(D("0.25"), None, D("28")))

    def test_meme_ammoniac_total_niveaux_differents(self):
        # 0,25 mg/L total : 0,0017 de NH3 à pH 7 et 0,0186 à pH 8 / 30 °C (sous 0,02),
        # mais 0,1029 à pH 9 / 28 °C (critique).
        self.assertEqual(_toxique("0.25", "7", "28"), [])
        self.assertEqual(_toxique("0.25", "8", "30"), [])
        self.assertEqual(_toxique("0.5", "8", "30")[0]["niveau"], "attention")  # 0,0372
        self.assertEqual(_toxique("0.25", "9", "28")[0]["niveau"], "critique")  # 0,1029

    def test_donnee_manquante_non_jugee(self):
        self.assertEqual(_toxique(None, "9", "30"), [])
        self.assertEqual(_toxique("1", None, "30"), [])
        self.assertEqual(_toxique("1", "9", None), [])
        self.assertEqual(alerte_ammoniac_toxique([], NH3, **CONTEXTE), [])

    def test_format_et_message(self):
        (alerte,) = _toxique("0.25", "9", "28")
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual(tuple(alerte["valeurs"]), CATALOGUE["AMMONIAC_TOXIQUE"].valeurs)
        self.assertEqual(alerte["code"], "AMMONIAC_TOXIQUE")
        self.assertEqual(
            {k: alerte["valeurs"][k] for k in ("valeur_mg_l", "ammoniac_total_mg_l", "ph", "temperature_c", "part_nh3_pct", "moment")},
            {
                "valeur_mg_l": D("0.1029"),
                "ammoniac_total_mg_l": D("0.25"),
                "ph": D("9"),
                "temperature_c": D("28"),
                "part_nh3_pct": D("41.16"),
                "moment": "APRES_MIDI",
            },
        )
        self.assertEqual(alerte["seuil"]["valeur"], D("0.05"))
        self.assertEqual(
            alerte["message"],
            "Ammoniac toxique (NH3) estimé à 0,1029 mg/L l'après-midi le 2026-11-26 à 15:00 "
            "(ammoniac total 0,25 mg/L, pH 9, eau à 28 °C : 41,16 % sous forme toxique), "
            "seuil critique : ≥ 0,05 mg/L.",
        )
