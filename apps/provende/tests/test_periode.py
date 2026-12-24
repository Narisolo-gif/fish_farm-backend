"""Retour 4 : consommation de provende saisie par période.

Spec : docs/superpowers/specs/2026-11-29-retour-4-provende-par-periode-design.md
"""
import importlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.bassins.models import Bassin
from apps.core.models import Role
from apps.core.roles import EMPLOYE, GESTIONNAIRE
from apps.ecloserie.models import Eclosion
from apps.effectifs.services import enregistrer_mouvement
from apps.lots.models import Lot, LotEclosion
from apps.provende.calculs import jours_periode, quantites_par_jour, repartir_par_jour
from apps.provende.models import ConsommationProvende, TypeProvende
from apps.provende.services import (
    enregistrer_distribution, enregistrer_periode, jours_manquants, total_journalier,
)
from apps.reproduction.models import Ponte, Reproduction

from .test_consommation import OutilsConsommation

User = get_user_model()
migration_periode = importlib.import_module("apps.provende.migrations.0006_periode")


class RepartitionTests(SimpleTestCase):
    def test_repartition_un_jour(self):
        jour = date(2026, 11, 20)
        self.assertEqual(repartir_par_jour(jour, jour, Decimal("1.250")), {jour: Decimal("1.250")})

    def test_repartition_sept_jours_exacte(self):
        debut = date(2026, 11, 21)
        parts = repartir_par_jour(debut, debut + timedelta(days=6), Decimal("1.000"))
        self.assertEqual(len(parts), 7)
        self.assertEqual([parts[debut + timedelta(days=i)] for i in range(6)], [Decimal("0.142")] * 6)
        self.assertEqual(parts[debut + timedelta(days=6)], Decimal("0.148"))
        self.assertEqual(sum(parts.values()), Decimal("1.000"))

    def test_repartition_zero(self):
        debut = date(2026, 11, 21)
        parts = repartir_par_jour(debut, debut + timedelta(days=2), Decimal("0"))
        self.assertEqual(sum(parts.values()), Decimal("0"))
        self.assertEqual(len(parts), 3)


class MigrationPeriodeTests(OutilsConsommation, TestCase):
    def test_migration_periode_un_jour(self):
        hier_soir = timezone.make_aware(
            datetime.combine(self.today - timedelta(days=1), time(22, 30)),
            timezone.get_current_timezone(),
        )
        saisie = ConsommationProvende.objects.create(
            bassin=self.stock, hapa=self.stock_hapa, provende=self._provende(),
            date_distribution=hier_soir, quantite_kg=Decimal("2.000"), utilisateur=self.user,
        )
        ConsommationProvende.objects.update(date_debut=None)

        migration_periode.periodes_d_un_jour(django_apps, None)

        saisie.refresh_from_db()
        self.assertEqual(saisie.date_debut, self.today - timedelta(days=1))
        self.assertEqual(jours_periode(saisie), (self.today - timedelta(days=1),) * 2)
        self.assertEqual(
            dict(quantites_par_jour([saisie])), {self.today - timedelta(days=1): Decimal("2.000")},
        )


class OutilsPeriode(OutilsConsommation):
    """Bassins propres au retour 4 : poissons présents depuis 20 jours."""

    URL = "/api/v1/provende/consommations-provende/periode/"

    def setUp(self):
        super().setUp()
        self.type_traitement, _ = TypeProvende.objects.get_or_create(type=TypeProvende.Type.TRAITEMENT)
        self.bt = self._bassin("PER-TRAIT", Bassin.Categorie.TRAITEMENT)
        self.ha = self._hapa(self.bt, "PER-A")
        self.hb = self._hapa(self.bt, "PER-B")
        self.bg = self._bassin("PER-REPRO", Bassin.Categorie.REPRODUCTION)
        for bassin, hapa in ((self.bt, self.ha), (self.bt, self.hb), (self.bg, None)):
            self._ajouter_effectif(bassin, hapa, day=self.today - timedelta(days=20))
        self.p_trait = self._provende_du(self.type_traitement)
        self.p_crois = self._provende_du(self.type_croissance)

    def _provende_du(self, type_provende):
        provende = self._provende(type_provende)
        provende.date_creation = self._jour(30)
        provende.save(update_fields=["date_creation"])
        return provende

    def _lot(self, reference):
        jour = self._jour(30)
        repro = Reproduction.objects.create(
            reference=f"R-{reference}", bassin=self._bassin(f"REP-{reference}", Bassin.Categorie.REPRODUCTION),
            espece="CARPE",
            date_ajout=jour, quantite_male=1, quantite_femelle=1,
        )
        ponte = Ponte.objects.create(
            reference=f"P-{reference}", reproduction=repro, date_ponte=jour, quantite_oeuf_obtenu=20,
        )
        eclosion = Eclosion.objects.create(
            reference=f"E-{reference}", ponte=ponte, date_eclosion=jour, quantite_alevins_obtenu=20,
        )
        lot = Lot.objects.create(
            reference=reference, date_creation=timezone.now(), espece="CARPE",
            utilisateur_createur=self.user, quantite_initiale=20,
        )
        LotEclosion.objects.create(
            lot=lot,
            eclosion=eclosion,
            quantite_alevins=20,
        )
        return lot

    def _jour(self, decalage):
        return self.today - timedelta(days=decalage)

    def _periode(self, *, bassin=None, provende=None, debut=7, fin=1, lignes=None):
        if lignes is None:
            lignes = [{"hapa": self.ha, "quantite_kg": Decimal("0.700")}]
        return enregistrer_periode(
            bassin=bassin or self.bt, provende=provende or self.p_trait,
            date_debut=self._jour(debut), date_fin=self._jour(fin),
            lignes=lignes, utilisateur=self.user,
        )


class SaisiePeriodeTests(OutilsPeriode, TestCase):
    def _cles(self, erreur):
        return set(erreur.exception.detail)

    def test_periode_plusieurs_hapas_une_transaction(self):
        saisies = self._periode(lignes=[
            {"hapa": self.ha, "quantite_kg": Decimal("0.700")},
            {"hapa": self.hb, "quantite_kg": Decimal("0.650")},
        ])
        self.assertEqual(len(saisies), 2)
        for saisie in saisies:
            self.assertEqual(jours_periode(saisie), (self._jour(7), self._jour(1)))
        self.assertEqual(saisies[1].quantite_kg, Decimal("0.650"))

    def test_bassin_sans_hapa_une_ligne(self):
        saisies = self._periode(bassin=self.bg, provende=self.p_crois,
                                lignes=[{"hapa": None, "quantite_kg": Decimal("42")}])
        self.assertIsNone(saisies[0].hapa_id)
        with self.assertRaises(ValidationError) as erreur:
            self._periode(bassin=self.bg, provende=self.p_crois, debut=20, fin=10, lignes=[
                {"hapa": None, "quantite_kg": Decimal("1")}, {"hapa": None, "quantite_kg": Decimal("1")},
            ])
        self.assertIn("lignes", self._cles(erreur))

    def test_hapa_manquant_doublon_ou_hors_bassin(self):
        cas = {
            "manquant": [{"hapa": None, "quantite_kg": Decimal("1")}],
            "doublon": [{"hapa": self.ha, "quantite_kg": Decimal("1")}, {"hapa": self.ha, "quantite_kg": Decimal("1")}],
            "hors bassin": [{"hapa": self.stock_hapa, "quantite_kg": Decimal("1")}],
        }
        for nom, lignes in cas.items():
            with self.subTest(cas=nom), self.assertRaises(ValidationError) as erreur:
                self._periode(lignes=lignes)
            self.assertTrue(self._cles(erreur) & {"id_hapa", "lignes"}, erreur.exception.detail)

    def test_dates_invalides(self):
        for debut, fin in ((1, -1), (1, 3), (32, 1)):
            with self.subTest(debut=debut, fin=fin), self.assertRaises(ValidationError) as erreur:
                self._periode(debut=debut, fin=fin)
            self.assertIn("date_fin", self._cles(erreur))

    def test_type_traitement_hors_traitement_et_inverse(self):
        with self.assertRaises(ValidationError) as erreur:
            self._periode(provende=self.p_crois)
        self.assertIn("id_provende", self._cles(erreur))
        with self.assertRaises(ValidationError) as erreur:
            self._periode(bassin=self.bg, provende=self.p_trait, lignes=[{"hapa": None, "quantite_kg": Decimal("1")}])
        self.assertIn("id_provende", self._cles(erreur))

    def test_periodes_adjacentes_acceptees_chevauchement_refuse(self):
        self._periode(debut=14, fin=8)
        self._periode(debut=7, fin=1)
        with self.assertRaises(ValidationError) as erreur:
            self._periode(debut=8, fin=8)
        self.assertIn("date_debut", self._cles(erreur))

    def test_provendes_differentes_meme_periode_acceptees(self):
        autre = self._provende_du(self.type_traitement)
        self._periode()
        self.assertEqual(len(self._periode(provende=autre)), 1)

    def test_lot_change_pendant_la_periode_refuse(self):
        hc = self._hapa(self.bt, "PER-C")
        lot_1, lot_2 = self._lot("PER-L1"), self._lot("PER-L2")
        for jour, type_mouvement, lot, quantite in (
            (20, "ENTREE", lot_1, 20), (5, "SORTIE", lot_1, 20), (4, "ENTREE", lot_2, 15),
        ):
            enregistrer_mouvement(
                bassin=self.bt, hapa=hc, espece="CARPE", type_mouvement=type_mouvement, quantite=quantite,
                date_evenement=self._jour(jour), saisi_par=self.user, lot_origine=lot,
            )
        with self.assertRaises(ValidationError) as erreur:
            self._periode(debut=6, fin=2, lignes=[{"hapa": hc, "quantite_kg": Decimal("1")}])
        self.assertIn("a changé pendant la période", str(erreur.exception.detail))
        self.assertEqual(len(self._periode(debut=3, fin=1, lignes=[{"hapa": hc, "quantite_kg": Decimal("1")}])), 1)

    def test_lot_change_le_jour_du_debut_refuse(self):
        hc = self._hapa(self.bt, "PER-D")
        lot_1, lot_2 = self._lot("PER-D1"), self._lot("PER-D2")
        for jour, type_mouvement, lot, quantite in (
            (20, "ENTREE", lot_1, 20), (5, "SORTIE", lot_1, 20), (5, "ENTREE", lot_2, 15),
        ):
            enregistrer_mouvement(
                bassin=self.bt, hapa=hc, espece="CARPE", type_mouvement=type_mouvement, quantite=quantite,
                date_evenement=self._jour(jour), saisi_par=self.user, lot_origine=lot,
            )
        with self.assertRaises(ValidationError) as erreur:
            self._periode(debut=5, fin=2, lignes=[{"hapa": hc, "quantite_kg": Decimal("1")}])
        self.assertIn("a changé pendant la période", str(erreur.exception.detail))

    def test_entree_le_jour_du_debut_acceptee(self):
        he = self._hapa(self.bt, "PER-E")
        enregistrer_mouvement(
            bassin=self.bt, hapa=he, espece="CARPE", type_mouvement="ENTREE", quantite=10,
            date_evenement=self._jour(4), saisi_par=self.user, lot_origine=self._lot("PER-E1"),
        )
        self.assertEqual(len(self._periode(debut=4, fin=1, lignes=[{"hapa": he, "quantite_kg": Decimal("1")}])), 1)

    def test_liste_filtree_par_dates_trouve_les_periodes(self):
        (saisie,) = self._periode(debut=7, fin=1)
        reponse = self.client.get(
            "/api/v1/provende/consommations-provende/",
            {"date_min": self._jour(5).isoformat(), "date_max": self._jour(3).isoformat()},
        )
        self.assertEqual(reponse.status_code, 200)
        lignes = reponse.data["results"] if isinstance(reponse.data, dict) else reponse.data
        self.assertIn(saisie.pk, [ligne["id"] for ligne in lignes])
        hors = self.client.get(
            "/api/v1/provende/consommations-provende/",
            {"date_min": self._jour(30).isoformat(), "date_max": self._jour(8).isoformat()},
        )
        lignes = hors.data["results"] if isinstance(hors.data, dict) else hors.data
        self.assertNotIn(saisie.pk, [ligne["id"] for ligne in lignes])

    def test_quantite_demesuree_refusee(self):
        corps = {
            "id_bassin": self.bt.pk, "id_provende": self.p_trait.pk,
            "date_debut": self._jour(3).isoformat(), "date_fin": self._jour(1).isoformat(),
            "lignes": [{"id_hapa": self.ha.pk, "quantite_g": 10_000_000_000}],
        }
        reponse = self.client.post(OutilsPeriode.URL, corps, format="json")
        self.assertEqual(reponse.status_code, 400)

    def test_cible_sans_poisson_refusee(self):
        vide = self._hapa(self.bt, "PER-VIDE")
        with self.assertRaises(ValidationError) as erreur:
            self._periode(lignes=[{"hapa": vide, "quantite_kg": Decimal("1")}])
        self.assertIn("id_hapa", self._cles(erreur))

    def test_erreur_sur_une_ligne_rien_ecrit(self):
        vide = self._hapa(self.bt, "PER-VIDE2")
        avant = ConsommationProvende.objects.count()
        with self.assertRaises(ValidationError):
            self._periode(lignes=[{"hapa": self.ha, "quantite_kg": Decimal("1")},
                                  {"hapa": vide, "quantite_kg": Decimal("1")}])
        self.assertEqual(ConsommationProvende.objects.count(), avant)

    def test_ancienne_saisie_meme_jour_refusee(self):
        donnees = {"bassin": self.bt, "hapa": self.ha, "provende": self.p_trait,
                   "date_distribution": self._date(5), "quantite_kg": Decimal("1.25")}
        saisie = enregistrer_distribution(dict(donnees), self.user)
        self.assertEqual(jours_periode(saisie), (self.today, self.today))
        donnees["date_distribution"] = self._date(1)
        with self.assertRaises(ValidationError) as erreur:
            enregistrer_distribution(donnees, self.user)
        self.assertIn("date_distribution", self._cles(erreur))

    def test_route_periode_et_droits(self):
        corps = {
            "id_bassin": self.bt.pk, "id_provende": self.p_trait.pk,
            "date_debut": self._jour(7).isoformat(), "date_fin": self._jour(1).isoformat(),
            "lignes": [{"id_hapa": self.ha.pk, "quantite_g": 700}, {"id_hapa": self.hb.pk, "quantite_g": 650}],
        }

        def client(libelle):
            compte = User.objects.create_user(
                username=f"per-{libelle[:4]}", role=Role.objects.get_or_create(libelle=libelle)[0], statut="ACTIF",
            )
            api = APIClient()
            api.force_authenticate(compte)
            return api

        self.assertEqual(client(GESTIONNAIRE).post(self.URL, corps, format="json").status_code, 403)
        self.assertEqual(APIClient().post(self.URL, corps, format="json").status_code, 401)
        reponse = client(EMPLOYE).post(self.URL, corps, format="json")
        self.assertEqual(reponse.status_code, 201, reponse.data)
        self.assertEqual([ligne["quantite_g"] for ligne in reponse.data], [700, 650])
        self.assertEqual(reponse.data[0]["date_debut"], self._jour(7).isoformat())
        self.assertEqual(reponse.data[0]["date_fin"], self._jour(1).isoformat())
        self.assertEqual(reponse.data[0]["nombre_jours"], 7)
        self.assertEqual(self.client.post(self.URL, {**corps, "lignes": []}, format="json").status_code, 400)


class LecteursPeriodeTests(OutilsPeriode, TestCase):
    def test_totaux_journaliers_repartis(self):
        self._periode(debut=6, fin=0, lignes=[{"hapa": self.ha, "quantite_kg": Decimal("0.700")}])
        jours = total_journalier(self.bt.pk, self._jour(6), self._jour(0), hapa_id=self.ha.pk)
        self.assertEqual([jour["date"] for jour in jours], [self._jour(i) for i in range(6, -1, -1)])
        self.assertEqual({jour["total_kg"] for jour in jours}, {Decimal("0.100")})
        self.assertEqual({jour["nombre_distributions"] for jour in jours}, {1})
        self.assertNotIn("distributions_restantes", jours[0])

    def test_exemple_du_contrat_a_jour(self):
        """docs/contrats/consommation_periode.exemple.json (GENERER_EXEMPLES=1 pour le régénérer)."""
        import json
        import os

        from apps.grossissement.tests.test_suivi import DOSSIER_EXEMPLES, _structure

        corps = {
            "id_bassin": self.bt.pk, "id_provende": self.p_trait.pk,
            "date_debut": self._jour(7).isoformat(), "date_fin": self._jour(1).isoformat(),
            "lignes": [{"id_hapa": self.ha.pk, "quantite_g": 700}, {"id_hapa": self.hb.pk, "quantite_g": 650}],
            "observation": "Appétit normal",
        }
        succes = self.client.post(OutilsPeriode.URL, corps, format="json").json()
        chevauchement = self.client.post(OutilsPeriode.URL, corps, format="json").json()
        totaux = self.client.get(
            "/api/v1/provende/consommations-provende/totaux-journaliers/",
            {"bassin": self.bt.pk, "hapa": self.ha.pk,
             "date_min": self._jour(2).isoformat(), "date_max": self._jour(1).isoformat()},
        ).json()
        exemple = {
            "saisie_par_periode": {
                "methode": "POST", "url": "/api/v1/provende/consommations-provende/periode/",
                "corps": {**corps, "id_bassin": "{id}", "id_provende": "{id}",
                          "lignes": [{"id_hapa": "{id}", "quantite_g": 700}, {"id_hapa": "{id}", "quantite_g": 650}]},
                "reponse_201": succes,
                "reponse_400_chevauchement": chevauchement,
            },
            "totaux_journaliers": {
                "methode": "GET",
                "url": "/api/v1/provende/consommations-provende/totaux-journaliers/?bassin=&hapa=&date_min=&date_max=",
                "reponse_200": totaux,
            },
        }
        chemin = DOSSIER_EXEMPLES / "consommation_periode.exemple.json"
        if os.environ.get("GENERER_EXEMPLES") == "1":
            chemin.write_text(json.dumps(exemple, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return
        self.assertTrue(chemin.exists(), f"Exemple absent : {chemin}")
        self.assertEqual(_structure(json.loads(chemin.read_text(encoding="utf-8"))), _structure(exemple))

    def test_jours_manquants_avec_periodes(self):
        self._periode(debut=6, fin=3, lignes=[{"hapa": self.ha, "quantite_kg": Decimal("0.400")}])
        self.assertEqual(
            jours_manquants(self.bt.pk, self._jour(6), self._jour(0), hapa_id=self.ha.pk),
            [self._jour(2), self._jour(1), self._jour(0)],
        )
