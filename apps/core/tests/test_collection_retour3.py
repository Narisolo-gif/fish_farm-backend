"""Rejeu Django de la collection Postman du retour 3 (durée prévue du traitement).

Mêmes règles que test_collection_flux_complet : vrais droits, codes HTTP,
vérifications, et aucun effet en base pour un refus. Rejouable deux fois.
"""
import importlib.util
import sys
import uuid

from django.test import TestCase

from .test_collection_flux_complet import (
    DOSSIER_POSTMAN,
    preparer_environnement_et_comptes,
    rejouer,
)

if str(DOSSIER_POSTMAN) not in sys.path:
    sys.path.insert(0, str(DOSSIER_POSTMAN))  # generer_retour3 importe generer_flux_complet
_spec = importlib.util.spec_from_file_location("generer_retour3", DOSSIER_POSTMAN / "generer_retour3.py")
gr3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gr3)


class CollectionRetour3Tests(TestCase):
    def setUp(self):
        self.environnement = preparer_environnement_et_comptes()

    def test_scenario_rejoue_deux_fois(self):
        for _ in range(2):
            variables = {**self.environnement, "fc_run": f"FC-{uuid.uuid4().hex[:8].upper()}"}
            rejouer(self, gr3.construire_dossiers(), variables)
