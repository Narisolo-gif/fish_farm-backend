"""Crée ou met à jour le compte technique du service IA (rôle « Service IA »).

    python manage.py creer_compte_service_ia                # création / mise à jour
    python manage.py creer_compte_service_ia --rotation     # nouveau mot de passe
    python manage.py creer_compte_service_ia --desactiver   # coupe l'accès

Mot de passe : variable d'environnement SERVICE_IA_PASSWORD si elle existe
(jamais affiché), sinon généré aléatoirement et affiché UNE SEULE FOIS.
Nom du compte : --username, sinon SERVICE_IA_USERNAME, sinon « service-ia ».
Aucun identifiant n'est écrit dans le code ni stocké en clair.
"""
import os
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.core.models import Role
from apps.core.roles import SERVICE_IA


NOM_PAR_DEFAUT = "service-ia"
VARIABLE_NOM = "SERVICE_IA_USERNAME"
VARIABLE_MOT_DE_PASSE = "SERVICE_IA_PASSWORD"


def revoquer_jetons(utilisateur):
    """Met sur liste noire tous les jetons de renouvellement encore valides du compte."""
    revoques = 0
    for jeton in OutstandingToken.objects.filter(user=utilisateur):
        _, cree = BlacklistedToken.objects.get_or_create(token=jeton)
        revoques += cree
    return revoques


class Command(BaseCommand):
    help = "Crée ou met à jour le compte technique du service IA (lecture seule du contexte-ia)."

    def add_arguments(self, parser):
        parser.add_argument("--username", help=f"Nom du compte (défaut : ${VARIABLE_NOM} ou {NOM_PAR_DEFAUT}).")
        actions = parser.add_mutually_exclusive_group()
        actions.add_argument(
            "--rotation", action="store_true",
            help="Nouveau mot de passe ; les sessions ouvertes (refresh) sont révoquées.",
        )
        actions.add_argument(
            "--desactiver", action="store_true",
            help="Désactive le compte (statut INACTIF) et révoque ses sessions.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        nom = options["username"] or os.environ.get(VARIABLE_NOM) or NOM_PAR_DEFAUT
        Utilisateur = get_user_model()
        compte = Utilisateur.objects.select_for_update().filter(username=nom).first()

        if compte is not None and (compte.role is None or compte.role.libelle != SERVICE_IA):
            # Ne jamais transformer le compte d'une personne en compte de service.
            raise CommandError(
                f"Le compte « {nom} » existe et n'est pas un compte Service IA : rien n'est modifié."
            )

        if options["desactiver"]:
            if compte is None:
                raise CommandError(f"Aucun compte « {nom} » à désactiver.")
            compte.statut = Utilisateur.Statut.INACTIF
            compte.is_active = False
            compte.save(update_fields=["statut", "is_active"])
            revoques = revoquer_jetons(compte)
            self.stdout.write(self.style.SUCCESS(
                f"Compte « {nom} » désactivé ; {revoques} session(s) révoquée(s)."
            ))
            return

        try:
            role = Role.objects.get(libelle=SERVICE_IA)
        except Role.DoesNotExist as exc:
            raise CommandError("Rôle « Service IA » absent : lancez d'abord `migrate`.") from exc

        creation = compte is None
        if creation:
            compte = Utilisateur(username=nom)
        compte.role = role
        compte.statut = Utilisateur.Statut.ACTIF
        compte.is_active = True
        compte.is_staff = False
        compte.is_superuser = False
        compte.must_change_password = False

        mot_de_passe = genere = None
        if creation or options["rotation"]:
            mot_de_passe = os.environ.get(VARIABLE_MOT_DE_PASSE)
            if mot_de_passe:
                try:
                    validate_password(mot_de_passe, compte)
                except ValidationError as exc:
                    raise CommandError(
                        f"{VARIABLE_MOT_DE_PASSE} refusé : " + " ".join(exc.messages)
                    ) from exc
            else:
                mot_de_passe = genere = secrets.token_urlsafe(32)
            compte.set_password(mot_de_passe)
        compte.save()

        if options["rotation"]:
            revoques = revoquer_jetons(compte)
            self.stdout.write(f"Rotation : {revoques} session(s) révoquée(s).")
        self.stdout.write(self.style.SUCCESS(
            f"Compte « {nom} » {'créé' if creation else 'mis à jour'} (rôle {SERVICE_IA}, ACTIF)."
        ))
        if genere is not None:
            self.stdout.write(self.style.WARNING(
                "Mot de passe généré, affiché UNE SEULE FOIS : copiez-le dans le .env du service IA "
                "(jamais versionné)."
            ))
            self.stdout.write(genere)
        elif mot_de_passe is not None:
            self.stdout.write(f"Mot de passe lu dans {VARIABLE_MOT_DE_PASSE} (non affiché).")
        else:
            self.stdout.write("Mot de passe inchangé (utilisez --rotation pour le renouveler).")
