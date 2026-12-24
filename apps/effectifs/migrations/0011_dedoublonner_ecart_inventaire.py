"""Doublon « Écart d'inventaire » dans les catégories de perte.

La migration 0003 créait « Écart d’inventaire » (apostrophe typographique) et la
0006 « Écart d'inventaire » (apostrophe droite) : deux libellés différents, donc
deux options dans la liste. On garde l'apostrophe droite (celle des autres
libellés) et on désactive l'autre, sans la supprimer : une perte qui l'aurait
utilisée garde son historique.
"""

from django.db import migrations

TYPOGRAPHIQUE = "Écart d’inventaire"
DROITE = "Écart d'inventaire"


def desactiver_doublon(apps, schema_editor):
    CategoriePerte = apps.get_model("effectifs", "CategoriePerte")
    if CategoriePerte.objects.filter(libelle=DROITE).exists():
        CategoriePerte.objects.filter(libelle=TYPOGRAPHIQUE).update(actif=False)


class Migration(migrations.Migration):

    dependencies = [
        ("effectifs", "0010_sortie_stock_vente"),
    ]

    operations = [
        migrations.RunPython(desactiver_doublon, migrations.RunPython.noop),
    ]
