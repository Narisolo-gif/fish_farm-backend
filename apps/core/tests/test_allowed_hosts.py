"""ALLOWED_HOSTS : lu dans DJANGO_ALLOWED_HOSTS ; hôtes du service IA acceptés par défaut."""
import os
from unittest import mock

from django.test import SimpleTestCase

from config.settings import liste_depuis_env


DEFAUT = "localhost,127.0.0.1,host.docker.internal,backend"


class AllowedHostsTests(SimpleTestCase):
    def test_lecture_de_la_variable(self):
        with mock.patch.dict(os.environ, {"DJANGO_ALLOWED_HOSTS": " api.ferme.mg , backend ,, "}):
            self.assertEqual(liste_depuis_env("DJANGO_ALLOWED_HOSTS", DEFAUT), ["api.ferme.mg", "backend"])

    def test_defaut_si_absente_ou_vide(self):
        attendu = ["localhost", "127.0.0.1", "host.docker.internal", "backend"]
        with mock.patch.dict(os.environ, {"DJANGO_ALLOWED_HOSTS": ""}):
            self.assertEqual(liste_depuis_env("DJANGO_ALLOWED_HOSTS", DEFAUT), attendu)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DJANGO_ALLOWED_HOSTS", None)
            self.assertEqual(liste_depuis_env("DJANGO_ALLOWED_HOSTS", DEFAUT), attendu)

    def test_hotes_du_service_ia_acceptes_hote_inconnu_refuse(self):
        # Route qui répond sans base : 401 si l'hôte est accepté, 400 s'il est refusé.
        for hote in ("host.docker.internal", "backend", "localhost"):
            with self.subTest(hote=hote):
                reponse = self.client.get("/api/auth/me/", HTTP_HOST=hote)
                self.assertEqual(reponse.status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me/", HTTP_HOST="pirate.example").status_code, 400)
