"""Retour 3 : durée prévue du traitement (25 jours), retard et clôture anticipée."""
from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.roles import DIRECTEUR
from apps.traitement.calculs import DUREE_TRAITEMENT_PREVUE_JOURS, etat_duree

from .test_hapas import OutilsTraitement, User

URL = "/api/v1/traitement/"
OUVERTURE = date(2026, 11, 1)


class EtatDureeTests(SimpleTestCase):
    def test_duree_prevue_de_25_jours(self):
        self.assertEqual(DUREE_TRAITEMENT_PREVUE_JOURS, 25)
        etat = etat_duree(OUVERTURE, None, aujourdhui=date(2026, 11, 11))
        self.assertEqual(etat, {
            "duree_prevue_jours": 25,
            "date_fin_prevue": date(2026, 11, 26),
            "jour_de_traitement": 10,
            "jours_restants": 15,
            "etat_duree": "EN_COURS",
        })

    def test_le_jour_prevu_n_est_pas_encore_un_retard(self):
        self.assertEqual(etat_duree(OUVERTURE, None, aujourdhui=date(2026, 11, 26))["etat_duree"], "EN_COURS")

    def test_en_retard_apres_la_fin_prevue(self):
        etat = etat_duree(OUVERTURE, None, aujourdhui=date(2026, 12, 1))
        self.assertEqual((etat["etat_duree"], etat["jour_de_traitement"], etat["jours_restants"]), ("EN_RETARD", 30, -5))

    def test_cloture_anticipee_ou_dans_les_temps(self):
        anticipe = etat_duree(OUVERTURE, date(2026, 11, 21), aujourdhui=date(2026, 12, 20))
        self.assertEqual((anticipe["etat_duree"], anticipe["jour_de_traitement"], anticipe["jours_restants"]),
                         ("CLOTURE_ANTICIPEE", 20, 5))
        for cloture in (date(2026, 11, 26), date(2026, 11, 30)):
            with self.subTest(cloture=cloture):
                self.assertEqual(etat_duree(OUVERTURE, cloture, aujourdhui=date(2026, 12, 20))["etat_duree"],
                                 "CLOTURE_DANS_LES_TEMPS")


class DureeTraitementApiTests(OutilsTraitement, TestCase):
    def setUp(self):
        super().setUp()
        compte = User.objects.create_user(
            username="duree-directeur", role=Role.objects.get_or_create(libelle=DIRECTEUR)[0], statut="ACTIF",
        )
        self.api = APIClient()
        self.api.force_authenticate(compte)

    def _traitement(self, reference, ouvert_il_y_a):
        bassin = self._bassin(f"TRT-{reference}")
        hapa = self._hapa(bassin, f"{reference}-H")
        return self._creer_traitement(
            bassin=bassin,
            date_ouverture=self.today - timedelta(days=ouvert_il_y_a),
            hapas=[{"id_hapa": hapa.pk, "effectif_initial": 10}],
        )

    def test_detail_et_liste_exposent_la_duree(self):
        traitement = self._traitement("DUREE-10", 10)
        detail = self.api.get(f"{URL}{traitement.pk}/").data
        self.assertEqual(detail["duree_prevue_jours"], 25)
        self.assertEqual(detail["date_fin_prevue"], (self.today + timedelta(days=15)).isoformat())
        self.assertEqual((detail["jour_de_traitement"], detail["jours_restants"]), (10, 15))
        self.assertEqual(detail["etat_duree"], "EN_COURS")
        liste = self.api.get(URL).data
        lignes = liste["results"] if isinstance(liste, dict) else liste
        self.assertIn("etat_duree", lignes[0])

    def test_filtre_en_retard(self):
        en_retard = self._traitement("DUREE-30", 30)
        a_l_heure = self._traitement("DUREE-5", 5)
        reponse = self.api.get(URL, {"etat_duree": "EN_RETARD"})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        lignes = reponse.data["results"] if isinstance(reponse.data, dict) else reponse.data
        ids = {ligne["id"] for ligne in lignes}
        self.assertIn(en_retard.pk, ids)
        self.assertNotIn(a_l_heure.pk, ids)
        self.assertEqual(self.api.get(URL, {"etat_duree": "AUTRE"}).status_code, 400)

    def test_apercu_signale_une_cloture_anticipee_sans_bloquer(self):
        traitement = self._traitement("DUREE-APERCU", 10)
        apercu = self.api.get(f"{URL}{traitement.pk}/apercu-cloture/").data
        self.assertEqual(apercu["date_fin_prevue"], (self.today + timedelta(days=15)).isoformat())
        self.assertTrue(apercu["cloture_anticipee"])
        self.assertIn("15 jours avant la fin prévue", apercu["avertissement"])
        self.assertTrue(apercu["cloturable"])

        ancien = self._traitement("DUREE-APERCU-30", 30)
        apercu = self.api.get(f"{URL}{ancien.pk}/apercu-cloture/").data
        self.assertFalse(apercu["cloture_anticipee"])
        self.assertIsNone(apercu["avertissement"])
