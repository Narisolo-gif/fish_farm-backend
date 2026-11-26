"""Rôle technique « Service IA » : lecture du seul contexte-ia (moindre privilège).

Si les identifiants du service IA fuient, on ne peut rien modifier ni lire de
donnée brute : toute autre route répond 403. Le rôle ne s'attribue jamais à
une personne par l'API. Identifiants générés à chaque test (aucun en dur).
"""
import secrets

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.permissions import MATRICE
from apps.core.roles import ADMINISTRATEUR, GESTIONNAIRE, SERVICE_IA, TOUS
from apps.grossissement.models import LotGrossissement
from apps.grossissement.tests.test_lot_grossissement import URL_LOTS, OutilsLotGrossissement


User = get_user_model()

URL_LOGIN = "/api/auth/login/"
URL_REFRESH = "/api/auth/refresh/"
# Échantillon représentatif de toutes les autres routes : (méthode, url).
ROUTES_REFUSEES = [
    ("get", "/api/roles/"),
    ("get", "/api/users/"),
    ("post", "/api/users/"),
    ("post", "/api/users/change-password/"),
    ("get", "/api/v1/bassins/"),
    ("post", "/api/v1/bassins/"),
    ("get", "/api/v1/bassins/hapas/"),
    ("get", "/api/v1/environnement/"),
    ("post", "/api/v1/environnement/"),
    ("get", "/api/v1/environnement/dernieres-mesures/"),
    ("get", "/api/v1/provende/"),
    ("get", "/api/v1/provende/types/"),
    ("get", "/api/v1/provende/consommations-provende/"),
    ("post", "/api/v1/provende/consommations-provende/"),
    ("get", "/api/v1/reproduction/reproductions/"),
    ("get", "/api/v1/reproduction/pontes/"),
    ("get", "/api/v1/ecloserie/"),
    ("get", "/api/v1/lots/"),
    ("post", "/api/v1/lots/"),
    ("get", "/api/v1/traitement/"),
    ("get", "/api/v1/stocks/"),
    ("get", "/api/v1/effectifs/"),
    ("get", "/api/v1/effectifs/evenements-mortalite-perte/"),
    ("post", "/api/v1/effectifs/evenements-mortalite-perte/"),
    ("get", "/api/v1/effectifs/causes-mortalite/"),
    ("get", "/api/v1/effectifs/sorties-stock/"),
    ("get", URL_LOTS),
    ("post", URL_LOTS),
    ("get", "/api/v1/grossissement/pesees/"),
    ("post", "/api/v1/grossissement/pesees/"),
]


class MatriceServiceIATests(TestCase):
    def test_service_ia_n_apparait_que_sur_contexte_ia(self):
        self.assertNotIn(SERVICE_IA, TOUS)
        autorisees = [
            (ressource, action)
            for ressource, actions in MATRICE.items()
            for action, roles in actions.items()
            if SERVICE_IA in roles
        ]
        self.assertEqual(autorisees, [("lots_grossissement", "contexte_ia")])

    def test_role_cree_par_migration(self):
        self.assertTrue(Role.objects.filter(libelle=SERVICE_IA).exists())


class CompteServiceIATests(OutilsLotGrossissement, TestCase):
    def setUp(self):
        super().setUp()
        self.mot_de_passe = secrets.token_urlsafe(24)
        self.compte = User.objects.create_user(
            username=f"service-ia-{secrets.token_hex(4)}",
            password=self.mot_de_passe,
            role=Role.objects.get(libelle=SERVICE_IA),
            statut="ACTIF",
        )
        _, _, sortie_id, _ = self._sortie_validee("LOT-IA", 100, il_y_a_jours=10)
        self.gross = LotGrossissement.objects.get(sortie_stock_id=sortie_id)
        self.url_contexte = f"{URL_LOTS}{self.gross.pk}/contexte-ia/"

    def _jetons(self):
        reponse = APIClient().post(
            URL_LOGIN, {"username": self.compte.username, "password": self.mot_de_passe},
            format="json",
        )
        self.assertEqual(reponse.status_code, 200, reponse.data)
        return reponse.data

    def _client(self, acces):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {acces}")
        return client

    def test_jwt_puis_lecture_du_contexte_ia(self):
        jetons = self._jetons()
        self.assertEqual(self._client(jetons["access"]).get(self.url_contexte).status_code, 200)
        renouveles = APIClient().post(URL_REFRESH, {"refresh": jetons["refresh"]}, format="json")
        self.assertEqual(renouveles.status_code, 200, renouveles.data)
        self.assertEqual(self._client(renouveles.data["access"]).get(self.url_contexte).status_code, 200)

    def test_toutes_les_autres_routes_refusees(self):
        client = self._client(self._jetons()["access"])
        routes = [
            *ROUTES_REFUSEES,
            ("get", f"{URL_LOTS}{self.gross.pk}/"),
            ("get", f"{URL_LOTS}{self.gross.pk}/suivi/"),
            ("get", f"{URL_LOTS}{self.gross.pk}/origine/"),
            ("patch", f"{URL_LOTS}{self.gross.pk}/"),
            ("post", f"{URL_LOTS}{self.gross.pk}/cloturer/"),
            ("get", f"/api/v1/bassins/{self.bassin_destination.pk}/"),
            ("delete", f"/api/v1/bassins/{self.bassin_destination.pk}/"),
            ("get", f"/api/v1/lots/{self.gross.lot_origine_id}/effectif/"),
        ]
        for methode, url in routes:
            with self.subTest(methode=methode, url=url):
                reponse = getattr(client, methode)(url, {}, format="json")
                self.assertEqual(reponse.status_code, 403, (methode, url, reponse.status_code))

    def test_me_et_logout_acceptes_change_password_refuse(self):
        jetons = self._jetons()
        client = self._client(jetons["access"])
        moi = client.get("/api/auth/me/")
        self.assertEqual(moi.status_code, 200)
        self.assertEqual(moi.data["role"]["libelle"], SERVICE_IA)
        change = client.post("/api/users/change-password/", {
            "ancien_mot_de_passe": self.mot_de_passe, "nouveau_mot_de_passe": secrets.token_urlsafe(16),
        }, format="json")
        self.assertEqual(change.status_code, 403)
        self.compte.refresh_from_db()
        self.assertTrue(self.compte.check_password(self.mot_de_passe))
        # Déconnexion : le refresh est révoqué.
        self.assertEqual(client.post("/api/auth/logout/", {"refresh": jetons["refresh"]}).status_code, 200)
        self.assertEqual(
            APIClient().post(URL_REFRESH, {"refresh": jetons["refresh"]}, format="json").status_code, 401
        )

    def test_pas_d_acces_a_l_admin_django(self):
        client = APIClient()
        client.force_login(self.compte)
        reponse = client.get("/admin/")
        self.assertEqual(reponse.status_code, 302)  # renvoyé vers la connexion : pas is_staff

    def test_compte_desactive_refuse(self):
        jetons = self._jetons()
        # Statut INACTIF seul : le jeton déjà émis n'ouvre plus rien.
        User.objects.filter(pk=self.compte.pk).update(statut="INACTIF")
        self.assertEqual(self._client(jetons["access"]).get(self.url_contexte).status_code, 403)
        # Désactivé complètement (comme la commande) : connexion et renouvellement refusés.
        User.objects.filter(pk=self.compte.pk).update(is_active=False)
        connexion = APIClient().post(
            URL_LOGIN, {"username": self.compte.username, "password": self.mot_de_passe},
            format="json",
        )
        self.assertEqual(connexion.status_code, 401)
        self.assertEqual(
            APIClient().post(URL_REFRESH, {"refresh": jetons["refresh"]}, format="json").status_code, 401
        )


class AttributionInterditeTests(TestCase):
    """Un humain ne reçoit jamais le rôle Service IA par l'API."""

    def setUp(self):
        self.role_ia = Role.objects.get(libelle=SERVICE_IA)
        self.admin = self._client(ADMINISTRATEUR)
        self.gerante = self._client(GESTIONNAIRE)

    def _client(self, libelle):
        utilisateur = User.objects.create_user(
            username=f"comptes-{secrets.token_hex(4)}", password=secrets.token_urlsafe(16),
            role=Role.objects.get_or_create(libelle=libelle)[0], statut="ACTIF",
        )
        client = APIClient()
        client.force_authenticate(utilisateur)
        return client

    def test_creation_et_modification_refusees(self):
        for client in (self.admin, self.gerante):
            with self.subTest(client=client):
                reponse = client.post("/api/users/", {
                    "username": f"humain-{secrets.token_hex(4)}", "role_id": self.role_ia.pk,
                }, format="json")
                self.assertEqual(reponse.status_code, 400, reponse.data)
                self.assertIn("role_id", reponse.data)
        employe = User.objects.create_user(
            username=f"employe-{secrets.token_hex(4)}", password=secrets.token_urlsafe(16),
            role=Role.objects.get_or_create(libelle="Employé")[0], statut="ACTIF",
        )
        reponse = self.admin.patch(f"/api/users/{employe.pk}/", {"role_id": self.role_ia.pk}, format="json")
        self.assertEqual(reponse.status_code, 400, reponse.data)
        employe.refresh_from_db()
        self.assertEqual(employe.role.libelle, "Employé")

    def test_role_et_compte_invisibles_dans_l_api(self):
        roles = self.admin.get("/api/roles/").data
        libelles = [role["libelle"] for role in (roles.get("results", roles) if isinstance(roles, dict) else roles)]
        self.assertNotIn(SERVICE_IA, libelles)
        self.assertEqual(self.admin.get(f"/api/roles/{self.role_ia.pk}/").status_code, 404)
        self.assertEqual(self.admin.delete(f"/api/roles/{self.role_ia.pk}/").status_code, 404)
        compte = User.objects.create_user(
            username=f"service-ia-{secrets.token_hex(4)}", password=secrets.token_urlsafe(16),
            role=self.role_ia, statut="ACTIF",
        )
        utilisateurs = self.gerante.get("/api/users/").data
        ids = [u["id"] for u in (utilisateurs.get("results", utilisateurs) if isinstance(utilisateurs, dict) else utilisateurs)]
        self.assertNotIn(compte.pk, ids)
        for methode, url in (
            ("patch", f"/api/users/{compte.pk}/"),
            ("post", f"/api/users/{compte.pk}/reset-password/"),
            ("delete", f"/api/users/{compte.pk}/"),
        ):
            with self.subTest(url=url, methode=methode):
                self.assertEqual(getattr(self.admin, methode)(url, {}, format="json").status_code, 404)


class DureeDesJetonsTests(TestCase):
    """Un jeton d'accès volé (non révocable) ne doit servir que peu de temps."""

    def test_acces_court_et_plus_court_que_le_refresh(self):
        from datetime import timedelta

        from django.conf import settings

        acces = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
        refresh = settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"]
        self.assertLessEqual(acces, timedelta(hours=1))
        self.assertLess(acces, refresh)
        self.assertTrue(settings.SIMPLE_JWT["ROTATE_REFRESH_TOKENS"])
        self.assertTrue(settings.SIMPLE_JWT["BLACKLIST_AFTER_ROTATION"])
