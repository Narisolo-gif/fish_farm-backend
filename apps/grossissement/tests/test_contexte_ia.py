"""Contexte d'élevage pour le service IA : route `contexte-ia` (lecture seule).

Agrégats uniquement : le test « aucune donnée brute » parcourt toute la
réponse et refuse identités, textes libres et lignes individuelles.

L'exemple `docs/contrats/contexte_ia.exemple.json` est produit par ce test :
    GENERER_EXEMPLES=1 python manage.py test apps.grossissement.tests.test_contexte_ia
"""
import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.effectifs.models import CategoriePerte, CauseMortalite, MouvementEffectif
from apps.effectifs.services import annuler_mouvement
from apps.grossissement.models import LotGrossissement
from apps.lots.models import Lot
from apps.provende.models import ConsommationProvende

from . import test_suivi
from .test_lot_grossissement import URL_LOTS
from .test_suivi import ENTREE, ScenarioSuivi, _local


User = get_user_model()

URL_EVENEMENTS = "/api/v1/effectifs/evenements-mortalite-perte/"
REFERENCE = date(2026, 3, 10)  # fenêtre : 2026-03-04 → 2026-03-10
CLES_RACINE = {"lot", "dernieres_valeurs", "alertes", "seuil", "calendrier", "contexte_elevage"}
# Champs qui ne doivent jamais quitter la plateforme (identités, textes libres,
# lignes brutes et identifiants internes de saisie).
CLES_INTERDITES = {
    "utilisateur", "id_user", "user", "username", "saisi_par", "saisi_par_username",
    "saisi_le", "annulee_par", "annulee_le", "validee_par", "evacue_par", "email",
    "first_name", "last_name", "observation", "justification", "justification_ecart",
    "remarques", "motif", "motif_annulation", "series", "pesee_id", "parametres_environnementaux",
    "mesures", "distributions", "mouvements", "evenements", "created_at", "updated_at",
}
TEXTE_SECRET = "TEXTE-LIBRE-CONFIDENTIEL"


def _toutes_les_cles(valeur):
    if isinstance(valeur, dict):
        for cle, element in valeur.items():
            yield cle
            yield from _toutes_les_cles(element)
    elif isinstance(valeur, list):
        for element in valeur:
            yield from _toutes_les_cles(element)


class ContexteIATests(ScenarioSuivi, TestCase):
    # Scénario S1 du suivi (ScenarioSuivi) et écriture des exemples, sans copie.
    _exemple = test_suivi.SuiviLotTests._exemple

    def setUp(self):
        super().setUp()
        self.bassin_destination.capacity = 2000  # en poissons
        self.bassin_destination.save(update_fields=["capacity"])

    def _contexte(self, date_reference=REFERENCE, client=None):
        return (client or self.client).get(
            f"{URL_LOTS}{self.gross.pk}/contexte-ia/",
            {"date_reference": date_reference.isoformat()},
        )

    def _ok(self, date_reference=REFERENCE):
        reponse = self._contexte(date_reference)
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.json()

    def _evenement(self, type_evenement, quantite, jour, **champs):
        reponse = self.client.post(URL_EVENEMENTS, {
            "type_evenement": type_evenement,
            "id_bassin": self.bassin_destination.pk,
            "espece": Lot.Espece.CARPE,
            "quantite": quantite,
            "date_evenement": _local(jour, 9).isoformat(),
            "justification": TEXTE_SECRET,
            "observation": TEXTE_SECRET,
            **champs,
        }, format="json")
        self.assertEqual(reponse.status_code, 201, reponse.data)
        return reponse.data

    def _scenario_fenetre(self):
        """Scénario S1 + saisies de la fenêtre du 2026-03-04 au 2026-03-10."""
        self._scenario_s1()
        # Eau : une mesure avant la fenêtre (ignorée), trois dans la fenêtre.
        self._environnement(date(2026, 3, 1), heure=5, oxygene="1.00")
        self._environnement(date(2026, 3, 5), heure=5, oxygene="3.00", temperature_eau="26.00")
        self._environnement(date(2026, 3, 8), heure=15, oxygene="7.00", temperature_eau="30.00")
        self._environnement(date(2026, 3, 9))  # 08:00 : 6,10 mg/L, 27,5 °C, pH 7,2
        # Provende : trois jours nourris, une distribution annulée (exclue).
        self._distribution("20", date(2026, 3, 5))
        self._distribution("10", date(2026, 3, 6))
        self._distribution("15", date(2026, 3, 8))
        self._distribution("99", date(2026, 3, 7))
        annulee = ConsommationProvende.objects.order_by("-id").first()
        ConsommationProvende.objects.filter(pk=annulee.pk).update(
            statut=ConsommationProvende.Statut.ANNULEE,
            motif_annulation=TEXTE_SECRET,
            annulee_par=self.user,
            annulee_le=timezone.now(),
        )
        # Morts : 12 avec cause (événement), 5 sans événement, 7 annulés (exclus).
        maladie = CauseMortalite.objects.get_or_create(libelle="Maladie")[0]
        self._evenement("MORTALITE", 12, date(2026, 3, 6), id_cause=maladie.pk)
        self._mortalite(5, date(2026, 3, 8))
        self._mortalite(7, date(2026, 3, 9))
        erreur = MouvementEffectif.objects.order_by("-id").first()
        annuler_mouvement(erreur.pk, motif_annulation=TEXTE_SECRET, saisi_par=self.user)
        # Perte : 3 par prédation.
        predation = CategoriePerte.objects.get_or_create(libelle="Prédation")[0]
        self._evenement("PERTE", 3, date(2026, 3, 7), id_categorie=predation.pk)

    # --- Contrat ---------------------------------------------------------

    def test_blocs_du_suivi_au_meme_format(self):
        self._scenario_fenetre()
        data = self._ok()
        self.assertEqual(set(data), CLES_RACINE)
        suivi = self.client.get(
            f"{URL_LOTS}{self.gross.pk}/suivi/", {"date_reference": REFERENCE.isoformat()}
        ).json()
        for bloc in ("lot", "dernieres_valeurs", "alertes", "seuil"):
            self.assertEqual(data[bloc], suivi[bloc], bloc)
        self.assertEqual(data["calendrier"], {"prochaine_pesee": suivi["calendrier"]["prochaine_pesee"]})

    def test_agregats_de_la_fenetre(self):
        self._scenario_fenetre()
        contexte = self._ok()["contexte_elevage"]
        self.assertEqual(
            (contexte["fenetre_jours"], contexte["date_debut"], contexte["date_fin"]),
            (7, "2026-03-04", "2026-03-10"),
        )
        self.assertEqual(contexte["bassin"], {
            "reference": "GROSS-DEST",
            "categorie": "GROSSISSEMENT",
            "capacite_poissons": 2000,
            "effectif_vivant_total": 930,  # 1 000 − 20 − 30 − 12 − 5 − 3
            "taux_occupation_pct": 46.5,
            "especes_presentes": ["CARPE"],
            "bassin_mixte": False,
            "autres_lots": [],
        })

        eau = contexte["eau"]
        self.assertEqual((eau["date_debut"], eau["nombre_mesures"]), ("2026-03-04", 3))
        self.assertEqual(eau["oxygene_mg_l"], {"min": 3.0, "moyenne": 5.37, "max": 7.0, "nombre": 3})
        self.assertEqual(eau["temperature_eau_c"]["max"], 30.0)
        self.assertEqual(eau["oxygene_aube_min"], {
            "valeur_mg_l": 3.0,
            "date_heure_mesure": "2026-03-05T05:00:00+03:00",
            "nombre_mesures_aube": 1,
        })
        self.assertEqual(eau["derniere_mesure"]["date_heure_mesure"], "2026-03-09T08:00:00+03:00")
        self.assertEqual(eau["derniere_mesure"]["ph"], 7.2)
        self.assertEqual(eau["derniere_mesure"]["ammoniac_toxique_estime_mg_l"], 0.0002)

        alimentation = contexte["alimentation"]
        self.assertEqual(alimentation["quantite_totale_kg"], 45.0)
        self.assertEqual(
            (alimentation["nombre_distributions"], alimentation["jours_nourris"]), (3, 3)
        )
        self.assertEqual(alimentation["moyenne_kg_par_jour_nourri"], 15.0)
        self.assertEqual(alimentation["types_provende"], ["CROISSANCE"])

        bloc = contexte["mortalite_pertes"]
        self.assertEqual(bloc["morts"], {
            "total": 17,
            "jours_avec_saisie": 2,
            "par_cause": [{"libelle": "Maladie", "quantite": 12}],
            "sans_cause": 5,
        })
        self.assertEqual(bloc["pertes"], {
            "total": 3,
            "jours_avec_saisie": 1,
            "par_categorie": [{"libelle": "Prédation", "quantite": 3}],
            "sans_categorie": 0,
        })

        tendance = contexte["tendance_croissance"]
        self.assertEqual(tendance["nombre_pesees_valides"], 2)
        self.assertEqual([p["date"] for p in tendance["points"]], ["2026-01-31", "2026-03-02"])
        self.assertEqual(tendance["points"][-1]["poids_moyen_g"], 80.0)

    def test_aucune_donnee_brute(self):
        self._scenario_fenetre()
        data = self._ok()
        cles = set(_toutes_les_cles(data))
        self.assertFalse(cles & CLES_INTERDITES, cles & CLES_INTERDITES)
        texte = json.dumps(data, ensure_ascii=False)
        self.assertNotIn(TEXTE_SECRET, texte)
        self.assertNotIn(self.user.username, texte)
        self.assertNotIn("PROV-SUIVI", texte)  # référence de provende : seulement le type

    def test_sans_saisie_null_et_pas_zero(self):
        contexte = self._ok(ENTREE + timedelta(days=3))["contexte_elevage"]
        self.assertEqual(contexte["date_debut"], "2026-01-01")  # coupée à la mise en place
        self.assertIsNone(contexte["eau"]["oxygene_mg_l"]["moyenne"])
        self.assertIsNone(contexte["eau"]["derniere_mesure"])
        self.assertIsNone(contexte["alimentation"]["quantite_totale_kg"])
        self.assertEqual(contexte["alimentation"]["jours_nourris"], 0)
        self.assertIsNone(contexte["mortalite_pertes"]["morts"]["total"])
        self.assertEqual(contexte["mortalite_pertes"]["morts"]["jours_avec_saisie"], 0)
        self.assertEqual(contexte["tendance_croissance"]["points"], [])

    def test_bassin_mixte(self):
        il_y_a = (self.today - ENTREE).days
        lot_t, _ = self._mettre_en_stock(
            "LOT-T", 200, il_y_a_jours=il_y_a + 1, espece=Lot.Espece.TILAPIA,
            hapa=self._hapa(self.bassin_stock, "STOCK-T"),
        )
        validee = self._valider(self._donnees_sortie(lot_t, 200, il_y_a_jours=il_y_a))
        self.assertEqual(validee.status_code, 201, validee.data)
        contexte = self._ok()["contexte_elevage"]
        self.assertEqual(contexte["bassin"]["especes_presentes"], ["CARPE", "TILAPIA"])
        self.assertTrue(contexte["bassin"]["bassin_mixte"])
        self.assertTrue(contexte["alimentation"]["bassin_mixte"])
        (autre,) = contexte["bassin"]["autres_lots"]
        self.assertEqual(set(autre), {"code", "espece"})

    # --- Droits et erreurs ------------------------------------------------

    def test_droits_et_erreurs(self):
        self.assertEqual(self._contexte(client=APIClient()).status_code, 401)
        reponse = self.client.get(
            f"{URL_LOTS}{self.gross.pk}/contexte-ia/", {"date_reference": "2026-02-30"}
        )
        self.assertEqual(reponse.status_code, 400)
        self.assertIn("date_reference", reponse.data)
        self.assertEqual(self.client.get(f"{URL_LOTS}999999/contexte-ia/").status_code, 404)
        for libelle in ("Employé", "Gestionnaire", "Directeur"):
            with self.subTest(role=libelle):
                compte = User.objects.create_user(
                    username=f"ia-{libelle}", password="test-password", statut="ACTIF",
                    role=Role.objects.get_or_create(libelle=libelle)[0],
                )
                client = APIClient()
                client.force_authenticate(compte)
                self.assertEqual(self._contexte(client=client).status_code, 200)
        # Lecture seule : aucune écriture possible sur cette route.
        reponse = self.client.post(f"{URL_LOTS}{self.gross.pk}/contexte-ia/", {})
        self.assertEqual(reponse.status_code, 405)

    def test_lot_cloture_fenetre_arretee_a_la_cloture(self):
        self._scenario_s1()
        self._peser(date(2026, 3, 17), 95, "28500")  # 300 g
        from apps.grossissement.services import cloturer_lot_grossissement

        cloturer_lot_grossissement(self.gross.pk, utilisateur=self.user)
        data = self._ok(self.today + timedelta(days=20))
        self.assertEqual(data["contexte_elevage"]["date_fin"], self.today.isoformat())
        self.assertEqual(data["alertes"], [])
        self.assertEqual(
            LotGrossissement.objects.get(pk=self.gross.pk).statut, LotGrossissement.Statut.CLOTURE
        )

    # --- Exemple du contrat (docs/contrats) ------------------------------

    def test_exemple_du_contrat_a_jour(self):
        self._scenario_fenetre()
        self._exemple("contexte_ia.exemple.json", self._ok())
