"""Rattache au lot présent les mortalités et pertes enregistrées sans lot (voir effectifs/rattrapage.py)."""
from django.db import migrations


def rattacher(apps, schema_editor):
    from apps.effectifs.rattrapage import rattacher_mouvements_sans_lot

    rattacher_mouvements_sans_lot(apps.get_model("effectifs", "MouvementEffectif"))


class Migration(migrations.Migration):
    dependencies = [
        ("effectifs", "0008_sortie_stock_sans_brouillon"),
    ]

    operations = [
        # Irréversible sans perte d'information utile : on ne retire pas un lot rattaché.
        migrations.RunPython(rattacher, migrations.RunPython.noop),
    ]
