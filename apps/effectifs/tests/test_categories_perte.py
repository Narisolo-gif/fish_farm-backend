import importlib

from django.apps import apps as registre_apps
from django.test import TestCase

from apps.effectifs.models import CategoriePerte

migration = importlib.import_module(
    "apps.effectifs.migrations.0011_dedoublonner_ecart_inventaire"
)

TYPOGRAPHIQUE = "Écart d’inventaire"
DROITE = "Écart d'inventaire"


class DoublonEcartInventaireTests(TestCase):
    def test_une_seule_categorie_ecart_active(self):
        actives = CategoriePerte.objects.filter(
            actif=True, libelle__in=[TYPOGRAPHIQUE, DROITE]
        )
        self.assertEqual(list(actives.values_list("libelle", flat=True)), [DROITE])

    def test_le_doublon_typographique_est_desactive_sans_suppression(self):
        doublon = CategoriePerte.objects.create(libelle=TYPOGRAPHIQUE)

        migration.desactiver_doublon(registre_apps, None)

        doublon.refresh_from_db()
        self.assertFalse(doublon.actif)
        self.assertTrue(CategoriePerte.objects.get(libelle=DROITE).actif)

    def test_rien_ne_change_sans_la_categorie_droite(self):
        CategoriePerte.objects.filter(libelle=DROITE).delete()
        seule = CategoriePerte.objects.create(libelle=TYPOGRAPHIQUE)

        migration.desactiver_doublon(registre_apps, None)

        seule.refresh_from_db()
        self.assertTrue(seule.actif)
