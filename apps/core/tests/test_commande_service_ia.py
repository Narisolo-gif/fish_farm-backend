"""Commande `creer_compte_service_ia` : création, rotation, désactivation.

Aucun mot de passe en dur : générés par `secrets` à chaque test.
"""
import os
import secrets
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.roles import SERVICE_IA


User = get_user_model()


def _lancer(*args, env=None):
    sortie = StringIO()
    variables = {"SERVICE_IA_PASSWORD": "", **(env or {})}
    with mock.patch.dict(os.environ, variables):
        if not variables["SERVICE_IA_PASSWORD"]:
            del os.environ["SERVICE_IA_PASSWORD"]
        call_command("creer_compte_service_ia", *args, stdout=sortie)
    return sortie.getvalue()


def _connexion(nom, mot_de_passe):
    return APIClient().post(
        "/api/auth/login/", {"username": nom, "password": mot_de_passe}, format="json"
    )


class CommandeServiceIATests(TestCase):
    def setUp(self):
        self.nom = f"service-ia-{secrets.token_hex(4)}"

    def test_creation_avec_mot_de_passe_genere_affiche_une_fois(self):
        sortie = _lancer("--username", self.nom)
        compte = User.objects.get(username=self.nom)
        self.assertEqual(compte.role.libelle, SERVICE_IA)
        self.assertEqual(compte.statut, "ACTIF")
        self.assertTrue(compte.is_active)
        self.assertFalse(compte.is_staff or compte.is_superuser or compte.must_change_password)
        mot_de_passe = sortie.strip().splitlines()[-1]
        self.assertGreaterEqual(len(mot_de_passe), 40)
        self.assertTrue(compte.check_password(mot_de_passe))
        self.assertEqual(_connexion(self.nom, mot_de_passe).status_code, 200)
        # Relancée : mise à jour, mot de passe inchangé et non réaffiché.
        sortie = _lancer("--username", self.nom)
        self.assertNotIn(mot_de_passe, sortie)
        self.assertIn("inchangé", sortie)
        compte.refresh_from_db()
        self.assertTrue(compte.check_password(mot_de_passe))

    def test_mot_de_passe_lu_dans_l_environnement_jamais_affiche(self):
        mot_de_passe = secrets.token_urlsafe(24)
        sortie = _lancer("--username", self.nom, env={"SERVICE_IA_PASSWORD": mot_de_passe})
        self.assertNotIn(mot_de_passe, sortie)
        self.assertTrue(User.objects.get(username=self.nom).check_password(mot_de_passe))

    def test_mot_de_passe_faible_refuse(self):
        with self.assertRaises(CommandError):
            _lancer("--username", self.nom, env={"SERVICE_IA_PASSWORD": "123"})
        self.assertFalse(User.objects.filter(username=self.nom).exists())

    def test_rotation_change_le_mot_de_passe_et_revoque_les_sessions(self):
        ancien = _lancer("--username", self.nom).strip().splitlines()[-1]
        refresh = _connexion(self.nom, ancien).data["refresh"]
        nouveau = _lancer("--username", self.nom, "--rotation").strip().splitlines()[-1]
        self.assertNotEqual(ancien, nouveau)
        self.assertEqual(_connexion(self.nom, ancien).status_code, 401)
        self.assertEqual(_connexion(self.nom, nouveau).status_code, 200)
        reponse = APIClient().post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(reponse.status_code, 401)

    def test_desactiver_puis_reactiver(self):
        mot_de_passe = _lancer("--username", self.nom).strip().splitlines()[-1]
        refresh = _connexion(self.nom, mot_de_passe).data["refresh"]
        _lancer("--username", self.nom, "--desactiver")
        compte = User.objects.get(username=self.nom)
        self.assertEqual((compte.statut, compte.is_active), ("INACTIF", False))
        self.assertEqual(_connexion(self.nom, mot_de_passe).status_code, 401)
        reponse = APIClient().post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(reponse.status_code, 401)
        # Relancée sans option : le compte est réactivé, même mot de passe.
        _lancer("--username", self.nom)
        self.assertEqual(_connexion(self.nom, mot_de_passe).status_code, 200)

    def test_nom_par_defaut_et_variable(self):
        _lancer()
        self.assertTrue(User.objects.filter(username="service-ia").exists())
        _lancer(env={"SERVICE_IA_USERNAME": self.nom})
        self.assertTrue(User.objects.filter(username=self.nom).exists())

    def test_ne_detourne_jamais_le_compte_d_une_personne(self):
        humain = User.objects.create_user(
            username=self.nom, password=secrets.token_urlsafe(16),
            role=Role.objects.get_or_create(libelle="Employé")[0],
        )
        for options in ((), ("--rotation",), ("--desactiver",)):
            with self.subTest(options=options):
                with self.assertRaises(CommandError):
                    _lancer("--username", self.nom, *options)
        humain.refresh_from_db()
        self.assertEqual((humain.role.libelle, humain.statut), ("Employé", "ACTIF"))

    def test_desactiver_un_compte_absent(self):
        with self.assertRaises(CommandError):
            _lancer("--username", self.nom, "--desactiver")
