import os
from unittest import mock

from django.test import SimpleTestCase

from config.settings import booleen_depuis_env, configuration_base_de_donnees


class ConfigurationDeploiementTests(SimpleTestCase):
    def test_debug_est_lu_comme_booleen(self):
        with mock.patch.dict(os.environ, {"DEBUG": "False"}):
            self.assertFalse(booleen_depuis_env("DEBUG", True))
        with mock.patch.dict(os.environ, {"DEBUG": "1"}):
            self.assertTrue(booleen_depuis_env("DEBUG", False))

    def test_debug_invalide_est_signale(self):
        with mock.patch.dict(os.environ, {"DEBUG": "peut-etre"}):
            with self.assertRaises(ValueError):
                booleen_depuis_env("DEBUG", True)

    def test_url_postgres_render_prioritaire_sur_les_variables_db(self):
        with mock.patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgres://render_user:secret@db.example:5432/fishfarm",
                "DB_NAME": "ancienne_base",
            },
        ):
            configuration = configuration_base_de_donnees()

        self.assertEqual(configuration["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(configuration["NAME"], "fishfarm")
        self.assertEqual(configuration["USER"], "render_user")
        self.assertEqual(configuration["HOST"], "db.example")

    def test_variables_db_locales_restent_supportees(self):
        variables_db = {
            "DB_NAME": "fish_farm",
            "DB_USER": "fish_farm",
            "DB_PASSWORD": "local_password",
            "DB_HOST": "db",
            "DB_PORT": "5432",
        }
        with mock.patch.dict(os.environ, variables_db, clear=True):
            configuration = configuration_base_de_donnees()

        self.assertEqual(configuration["NAME"], "fish_farm")
        self.assertEqual(configuration["HOST"], "db")
        self.assertEqual(configuration["PORT"], "5432")
