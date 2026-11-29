"""Rejeu Django de la collection Postman du retour 6 (destination par hapa, sortie vente).

Mêmes règles que test_collection_flux_complet : vrais droits, codes HTTP,
vérifications, et aucun effet en base pour un refus. Rejouable deux fois.
"""
import importlib.util
import sys
import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.core.models import Role

from .test_collection_flux_complet import COMPTES, DOSSIER_POSTMAN, rejouer, variables_environnement

if str(DOSSIER_POSTMAN) not in sys.path:
    sys.path.insert(0, str(DOSSIER_POSTMAN))  # generer_retour6 importe generer_flux_complet
_spec = importlib.util.spec_from_file_location("generer_retour6", DOSSIER_POSTMAN / "generer_retour6.py")
gr6 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gr6)


class CollectionRetour6Tests(TestCase):
    def setUp(self):
        self.environnement = variables_environnement()
        for cle_nom, cle_mdp, libelle in COMPTES:
            get_user_model().objects.create_user(
                username=self.environnement[cle_nom],
                password=self.environnement[cle_mdp],
                role=Role.objects.get_or_create(libelle=libelle)[0],
                statut="ACTIF",
            )

    def test_scenario_rejoue_deux_fois(self):
        for _ in range(2):
            variables = {**self.environnement, "fc_run": f"FC-{uuid.uuid4().hex[:8].upper()}"}
            rejouer(self, gr6.construire_dossiers(), variables)
