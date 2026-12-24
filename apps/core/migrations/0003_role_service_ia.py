from django.db import migrations


SERVICE_IA = "Service IA"


def creer_role(apps, schema_editor):
    """Rôle technique du service IA : lecture du seul contexte-ia (voir roles.py)."""
    Role = apps.get_model("core", "Role")
    Role.objects.get_or_create(
        libelle=SERVICE_IA,
        defaults={"description": "Compte technique du service IA : lecture seule du contexte d'élevage agrégé."},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_roles_metier"),
    ]

    operations = [
        # Retour arrière sans effet : le compte de service peut déjà porter ce rôle.
        migrations.RunPython(creer_role, migrations.RunPython.noop),
    ]
