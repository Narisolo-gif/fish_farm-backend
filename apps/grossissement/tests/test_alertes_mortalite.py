"""Alertes de mortalité : règles pures (sans base).

Seuils PROVISOIRES du grossissement (document validé par l'exploitant) :
jour ≥ 0,2 % avec au moins 5 morts / ≥ 1 % ; 5 jours ≥ 1 % / ≥ 2,5 % ;
cycle ≥ 10 % / ≥ 20 % ; après la mise en place (7 jours) ≥ 3 % / ≥ 10 %.
Persistance des règles du jour et des 5 jours : 7 jours.

`python manage.py test apps.grossissement.tests.test_alertes_mortalite`
"""
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from apps.grossissement.alertes import CATALOGUE, CLES_ALERTE
from apps.grossissement.calculs import alerte_mortalite, constats_mortalite
from apps.monitoring.seuils import Seuil


ENTREE = date(2026, 1, 1)


def _seuil(regle, niveau, valeur, **options):
    return Seuil(
        regle=regle, niveau=niveau, comparaison="GE", valeur=D(valeur),
        statut="PROVISOIRE", source=f"Source {regle}", **options,
    )


SEUILS = {
    "MORTALITE_JOUR": {
        "attention": _seuil("MORTALITE_JOUR", "attention", "0.2", nombre_minimal=5, persistance_jours=7),
        "critique": _seuil("MORTALITE_JOUR", "critique", "1", persistance_jours=7),
    },
    "MORTALITE_GLISSANTE": {
        "attention": _seuil("MORTALITE_GLISSANTE", "attention", "1", fenetre_jours=5, persistance_jours=7),
        "critique": _seuil("MORTALITE_GLISSANTE", "critique", "2.5", fenetre_jours=5, persistance_jours=7),
    },
    "MORTALITE_CYCLE": {
        "attention": _seuil("MORTALITE_CYCLE", "attention", "10"),
        "critique": _seuil("MORTALITE_CYCLE", "critique", "20"),
    },
    "MORTALITE_APRES_TRANSFERT": {
        "attention": _seuil("MORTALITE_APRES_TRANSFERT", "attention", "3", fenetre_jours=7),
        "critique": _seuil("MORTALITE_APRES_TRANSFERT", "critique", "10", fenetre_jours=7),
    },
}


def _jour(n):
    """Jour de cycle n (J0 = mise en place)."""
    return ENTREE + timedelta(days=n)


def _constats(morts, reference, initial=3000, seuils=SEUILS):
    """`morts` : {jour de cycle: morts}. Effectif = initial − morts cumulés."""
    morts_par_jour = {_jour(n): quantite for n, quantite in morts.items()}

    def effectif_fin_du_jour(jour):
        return initial - sum(q for j, q in morts_par_jour.items() if j <= jour)

    return constats_mortalite(
        morts_par_jour=morts_par_jour,
        effectif_fin_du_jour=effectif_fin_du_jour,
        effectif_initial=initial,
        date_entree=ENTREE,
        date_reference=_jour(reference),
        seuils=seuils,
    )


def _resume(constats):
    return {(c.regle, c.niveau) for c in constats}


class JournaliereTests(unittest.TestCase):
    def test_exemple_du_document_lot_de_3000(self):
        # 6 morts = 0,2 % → attention ; 30 morts = 1 % → critique.
        self.assertIn(("JOURNALIERE", "attention"), _resume(_constats({20: 6}, 20)))
        self.assertIn(("JOURNALIERE", "critique"), _resume(_constats({20: 30}, 20)))
        self.assertEqual(_constats({20: 5}, 20), [])  # 0,17 %

    def test_minimum_de_5_morts_pour_l_attention(self):
        # Lot de 1 000 : 4 morts = 0,4 % mais moins de 5 morts → rien.
        self.assertEqual(_constats({20: 4}, 20, initial=1000), [])
        self.assertIn(("JOURNALIERE", "attention"), _resume(_constats({20: 5}, 20, initial=1000)))

    def test_denominateur_effectif_au_debut_du_jour(self):
        # 2 971 vivants au début de J21 (29 morts à J20) : 30 morts = 1,01 % → critique.
        (constat,) = [c for c in _constats({20: 29, 21: 30}, 21) if c.regle == "JOURNALIERE"]
        self.assertEqual((constat.denominateur, constat.date_fin), (2971, _jour(21)))

    def test_persistance_7_jours(self):
        for reference, attendu in ((20, True), (26, True), (27, False)):
            with self.subTest(reference=reference):
                journaliere = [c for c in _constats({20: 40}, reference) if c.regle == "JOURNALIERE"]
                self.assertEqual(bool(journaliere), attendu)
        # Le jour franchi est indiqué.
        (constat,) = [c for c in _constats({20: 40}, 25) if c.regle == "JOURNALIERE"]
        self.assertEqual(constat.date_fin, _jour(20))

    def test_jour_sans_saisie_n_est_pas_zero(self):
        # Aucun jour saisi dans la période : aucune règle n'est jugée, rien n'est inventé.
        self.assertEqual(_constats({}, 20), [])


class GlissanteTests(unittest.TestCase):
    def test_cumul_sur_5_jours(self):
        # 4 jours à 8 morts (0,27 %/j, chacun déjà « attention » au jour) : 32 morts = 1,07 % sur 5 jours.
        resume = _resume(_constats({16: 8, 17: 8, 18: 8, 20: 8}, 20))
        self.assertIn(("GLISSANTE", "attention"), resume)
        (constat,) = [c for c in _constats({16: 8, 17: 8, 18: 8, 20: 8}, 20) if c.regle == "GLISSANTE"]
        self.assertEqual((constat.date_debut, constat.date_fin), (_jour(16), _jour(20)))
        self.assertEqual((constat.morts, constat.denominateur, constat.jours_avec_saisie), (32, 3000, 4))

    def test_fenetre_coupee_a_la_mise_en_place(self):
        (constat,) = [c for c in _constats({1: 40}, 2) if c.regle == "GLISSANTE"]
        self.assertEqual((constat.date_debut, constat.date_fin), (ENTREE, _jour(2)))


class CycleEtTransfertTests(unittest.TestCase):
    def test_cumul_du_cycle_sur_l_effectif_initial(self):
        morts = {n: 10 for n in range(10, 100, 3)}  # 30 jours × 10 = 300 morts = 10 %
        constats = _constats(morts, 120)
        self.assertEqual(_resume(constats), {("CYCLE", "attention")})
        (constat,) = constats
        self.assertEqual((constat.morts, constat.denominateur), (300, 3000))
        self.assertEqual((constat.date_debut, constat.date_fin), (ENTREE, _jour(120)))

    def test_apres_transfert_pendant_la_fenetre_seulement(self):
        # 90 morts sur 3 000 transférés dans les 7 jours = 3 % → attention.
        morts = {1: 30, 3: 30, 6: 30}
        self.assertIn(("APRES_TRANSFERT", "attention"), _resume(_constats(morts, 7)))
        self.assertNotIn("APRES_TRANSFERT", {c.regle for c in _constats(morts, 8)})


class AlerteMortaliteTests(unittest.TestCase):
    def test_la_plus_grave_puis_la_plus_prioritaire(self):
        # J20 : 40 morts → jour critique, 5 jours attention ; une seule alerte.
        (alerte,) = alerte_mortalite(_constats({20: 40}, 22))
        self.assertEqual(set(alerte), CLES_ALERTE)
        self.assertEqual((alerte["code"], alerte["niveau"]), ("MORTALITE_ELEVEE", "critique"))
        self.assertEqual(alerte["valeurs"]["regle"], "JOURNALIERE")
        self.assertEqual(tuple(alerte["valeurs"]), CATALOGUE["MORTALITE_ELEVEE"].valeurs)
        self.assertEqual(alerte["valeurs"], {
            "regle": "JOURNALIERE",
            "morts": 40,
            "taux_pct": D("1.33"),
            "date_debut": _jour(20),
            "date_fin": _jour(20),
            "fenetre_jours": 1,
            "jours_avec_saisie": 1,
            "denominateur": {"valeur": 3000, "type": "effectif_debut_jour"},
            "nombre_minimal_morts": None,
        })
        self.assertEqual(
            alerte["seuil"],
            {"valeur": D("1"), "unite": "%", "statut": "PROVISOIRE", "source": "Source MORTALITE_JOUR"},
        )
        self.assertEqual(
            alerte["message"],
            "Mortalité élevée : 40 morts le 2026-01-21, soit 1,33 % de l'effectif au début "
            "du jour (3000) ; seuil critique : ≥ 1 %.",
        )

    def test_une_regle_plus_grave_l_emporte_sur_la_priorite(self):
        # Cycle à 20 % (critique) et jour seulement « attention » : le cycle l'emporte.
        morts = {n: 20 for n in range(0, 150, 5)}  # 30 × 20 = 600 = 20 %
        morts[150] = 7
        (alerte,) = alerte_mortalite(_constats(morts, 150))
        self.assertEqual((alerte["valeurs"]["regle"], alerte["niveau"]), ("CYCLE", "critique"))
        self.assertEqual(alerte["valeurs"]["denominateur"]["type"], "nombre_initial")

    def test_aucune_alerte(self):
        self.assertEqual(alerte_mortalite([]), [])
        self.assertEqual(_constats({5: 1}, 4), [])  # mort saisie après la date de référence
        self.assertEqual(_constats({20: 40}, 20, seuils={}), [])  # aucun seuil défini
