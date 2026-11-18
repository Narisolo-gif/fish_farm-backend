"""Un hapa contient un lot à la fois : présence, rattachement des morts, effectif d'un lot.

Scénario du bug : le lot A est traité dans un hapa (3 morts), clôturé et mis en
stock ; le lot B entre le même jour dans le même hapa. Les 3 morts de A ne
doivent jamais être comptés pour B, et A ne doit pas rester « présent ».
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.effectifs.calculs import effectifs_lot, lots_presents_dans_hapa
from apps.effectifs.models import EvenementMortalitePerte, MouvementEffectif
from apps.effectifs.services import enregistrer_mouvement
from apps.lots.models import Lot
from apps.stocks.tests.test_hapas import MiseEnStockHapaTests
from apps.traitement.services import cloturer_traitement, creer_traitement, effectifs_traitement


URL_EVENEMENTS = "/api/v1/effectifs/evenements-mortalite-perte/"


class LotDansHapaTests(MiseEnStockHapaTests):
    def setUp(self):
        super().setUp()
        # Lot A : 10 + 10 alevins, 3 morts dans le hapa 1, clôture, stock de 17.
        self.lot_a, self.traitement_a = self._traitement(finals=(7, 10))
        self.morts_a = EvenementMortalitePerte.objects.get(hapa=self.treatment_hapa1)
        self._creer_mise(self.lot_a, lignes=[(self.stock_hapa1, 17)])
        # Lot B : entre le même jour dans les mêmes hapas de traitement.
        self.lot_b = self._lot(quantite=20)
        self.traitement_b = creer_traitement(
            {
                "lot": self.lot_b,
                "bassin": self.treatment_bassin,
                "used_provende": self.provende,
                "date_ouverture": self.today,
                "effectif_initial": 20,
                "hapas": [
                    {"id_hapa": self.treatment_hapa1.pk, "effectif_initial": 10},
                    {"id_hapa": self.treatment_hapa2.pk, "effectif_initial": 10},
                ],
            },
            self.user,
        )

    def _client(self, libelle="Gestionnaire"):
        compte = get_user_model().objects.create_user(
            username=f"lecteur-{libelle}-{self.lot_counter}",
            role=Role.objects.get_or_create(libelle=libelle)[0],
            statut="ACTIF",
        )
        client = APIClient()
        client.force_authenticate(compte)
        return client

    def test_seul_le_nouveau_lot_est_present_dans_le_hapa(self):
        self.assertEqual(lots_presents_dans_hapa(self.treatment_hapa1.pk), {self.lot_b.pk: 10})

    def test_un_lot_parti_avec_des_morts_sans_lot_ne_laisse_pas_de_fantome(self):
        """Mortalité ancienne enregistrée sans lot : le hapa vidé redevient vide."""
        hapa = self._hapa(self.treatment_bassin, "ANCIEN")
        lot = self._lot()
        commun = {"bassin": self.treatment_bassin, "hapa": hapa, "espece": Lot.Espece.CARPE,
                  "date_evenement": self.today, "saisi_par": self.user}
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.ENTREE, quantite=10,
                              lot_origine=lot, **commun)
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.MORTALITE, quantite=2, **commun)
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.SORTIE, quantite=8,
                              lot_origine=lot, **commun)
        self.assertEqual(lots_presents_dans_hapa(hapa.pk), {})

    def test_mortalite_rattachee_au_lot_present(self):
        self.assertEqual(self.morts_a.mouvement.lot_origine_id, self.lot_a.pk)
        morts_b = self._mortalite(self.treatment_bassin, self.treatment_hapa1, quantity=2)
        self.assertEqual(morts_b.mouvement.lot_origine_id, self.lot_b.pk)

    def test_api_des_mortalites_filtre_par_lot(self):
        client = self._client()
        reponse = client.get(URL_EVENEMENTS, {"lot": self.lot_a.pk})
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual([e["id"] for e in reponse.data], [self.morts_a.pk])
        self.assertEqual(reponse.data[0]["id_lot"], self.lot_a.pk)
        self.assertEqual(reponse.data[0]["reference_lot"], self.lot_a.reference)
        self.assertEqual(client.get(URL_EVENEMENTS, {"lot": self.lot_b.pk}).data, [])
        self.assertEqual(client.get(URL_EVENEMENTS, {"lot": "abc"}).status_code, 400)

    def test_morts_du_lot_dans_un_bassin_donne(self):
        """Suivi en stock : les morts du traitement ne sont pas ceux du stock."""
        client = self._client()
        filtres = {"lot": self.lot_a.pk, "bassin": self.stock.pk}
        self.assertEqual(client.get(URL_EVENEMENTS, filtres).data, [])
        self.assertEqual(client.get(f"{URL_EVENEMENTS}totaux/", filtres).data["par_type"], [])
        totaux = client.get(f"{URL_EVENEMENTS}totaux/", {"lot": self.lot_a.pk}).data["par_type"]
        self.assertEqual(totaux, [{"type_evenement": "MORTALITE", "total": 3}])
        self.assertEqual(client.get(f"{URL_EVENEMENTS}totaux/", {"lot": self.lot_b.pk}).data["par_type"], [])
        self.assertEqual(client.get(f"{URL_EVENEMENTS}totaux/", {"lot": "abc"}).status_code, 400)

    def test_fiche_du_traitement_compte_le_lot_et_non_le_hapa(self):
        actuels = {l["id_hapa"]: l["effectif_actuel"] for l in effectifs_traitement(self.traitement_a)}
        self.assertEqual(actuels, {self.treatment_hapa1.pk: 0, self.treatment_hapa2.pk: 0})
        actuels_b = {l["id_hapa"]: l["effectif_actuel"] for l in effectifs_traitement(self.traitement_b)}
        self.assertEqual(actuels_b, {self.treatment_hapa1.pk: 10, self.treatment_hapa2.pk: 10})

    def test_traitement_antidate_sur_un_hapa_occupe_refuse(self):
        cloturer_traitement(self.traitement_b.pk)  # B clôturé, toujours dans les hapas
        with self.assertRaises(ValidationError) as erreur:
            creer_traitement(
                {
                    "lot": self._lot(),
                    "bassin": self.treatment_bassin,
                    "used_provende": self.provende,
                    "date_ouverture": self.today - timedelta(days=3),
                    "effectif_initial": 10,
                    "hapas": [{"id_hapa": self.treatment_hapa1.pk, "effectif_initial": 10}],
                },
                self.user,
            )
        self.assertIn("hapas", erreur.exception.detail)

    def _mouvement_stock(self, type_mouvement, quantite, lot=None):
        return enregistrer_mouvement(
            bassin=self.stock, hapa=self.stock_hapa1, espece=Lot.Espece.CARPE,
            type_mouvement=type_mouvement, quantite=quantite, date_evenement=self.today,
            saisi_par=self.user, lot_origine=lot,
        )

    def test_hapa_de_stock_vide_apres_des_morts_accepte_un_nouveau_lot(self):
        """A (17) perd 2 poissons en stock puis sort (15) : le hapa est vide, pas « occupé par A »."""
        self._mouvement_stock(MouvementEffectif.TypeMouvement.MORTALITE, 2)
        self._mouvement_stock(MouvementEffectif.TypeMouvement.SORTIE, 15, lot=self.lot_a)
        cloturer_traitement(self.traitement_b.pk)
        self._creer_mise(self.lot_b, lignes=[(self.stock_hapa1, 20)])
        self.assertEqual(lots_presents_dans_hapa(self.stock_hapa1.pk), {self.lot_b.pk: 20})

    def test_sortie_d_un_lot_avec_des_morts_non_attribuees(self):
        from apps.effectifs.services import calculer_lignes_sortie

        self._mouvement_stock(MouvementEffectif.TypeMouvement.MORTALITE, 2)
        lignes = calculer_lignes_sortie(self.lot_a, self.today)
        self.assertEqual([(l["hapa"].pk, l["quantite"]) for l in lignes], [(self.stock_hapa1.pk, 15)])

    def test_rattrapage_des_morts_enregistrees_sans_lot(self):
        """Historique : une mortalité sans lot est rattachée au lot alors seul présent."""
        from apps.effectifs.rattrapage import rattacher_mouvements_sans_lot

        hapa = self._hapa(self.treatment_bassin, "HISTORIQUE")
        commun = {"bassin": self.treatment_bassin, "hapa": hapa, "espece": Lot.Espece.CARPE,
                  "date_evenement": self.today, "saisi_par": self.user}
        lot_x, lot_y = self._lot(), self._lot()
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.ENTREE, quantite=10,
                              lot_origine=lot_x, **commun)
        mort_x = enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.MORTALITE, quantite=2, **commun)
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.SORTIE, quantite=8,
                              lot_origine=lot_x, **commun)
        enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.ENTREE, quantite=5,
                              lot_origine=lot_y, **commun)
        mort_y = enregistrer_mouvement(type_mouvement=MouvementEffectif.TypeMouvement.PERTE, quantite=1, **commun)
        MouvementEffectif.objects.filter(pk__in=[mort_x.pk, mort_y.pk]).update(lot_origine=None)

        self.assertEqual(rattacher_mouvements_sans_lot(MouvementEffectif), 2)
        mort_x.refresh_from_db()
        mort_y.refresh_from_db()
        self.assertEqual((mort_x.lot_origine_id, mort_y.lot_origine_id), (lot_x.pk, lot_y.pk))
        self.assertEqual(rattacher_mouvements_sans_lot(MouvementEffectif), 0)  # idempotent

    def test_effectif_vivant_d_un_lot(self):
        self.assertEqual(
            effectifs_lot(self.lot_a.pk),
            [{"id_bassin": self.stock.pk, "id_hapa": self.stock_hapa1.pk, "effectif": 17}],
        )
        self.assertEqual(sum(l["effectif"] for l in effectifs_lot(self.lot_b.pk)), 20)

    def test_endpoint_effectif_d_un_lot(self):
        client = self._client("Employé")
        reponse = client.get(f"/api/v1/lots/{self.lot_a.pk}/effectif/")
        self.assertEqual(reponse.status_code, 200, reponse.data)
        self.assertEqual(reponse.data["id_lot"], self.lot_a.pk)
        self.assertEqual(reponse.data["effectif_vivant"], 17)
        self.assertEqual(reponse.data["date"], self.today.isoformat())
        self.assertEqual(reponse.data["repartition"], [{
            "id_bassin": self.stock.pk, "reference_bassin": self.stock.reference,
            "id_hapa": self.stock_hapa1.pk, "nom_hapa": self.stock_hapa1.nom, "effectif": 17,
        }])
        hier = (self.today - timedelta(days=1)).isoformat()
        self.assertEqual(client.get(f"/api/v1/lots/{self.lot_a.pk}/effectif/", {"date": hier}).data["effectif_vivant"], 0)
        self.assertEqual(client.get(f"/api/v1/lots/{self.lot_a.pk}/effectif/", {"date": "x"}).status_code, 400)
        self.assertEqual(APIClient().get(f"/api/v1/lots/{self.lot_a.pk}/effectif/").status_code, 401)


# Les tests hérités sont déjà exécutés par MiseEnStockHapaTests.
for _nom in dir(MiseEnStockHapaTests):
    if _nom.startswith("test_"):
        setattr(LotDansHapaTests, _nom, None)
