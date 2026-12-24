import django.db.models.deletion
from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError


def migrer_origines_existantes(apps, schema_editor):
    Lot = apps.get_model("lots", "Lot")
    LotEclosion = apps.get_model("lots", "LotEclosion")
    LotEclosion.objects.bulk_create(
        [
            LotEclosion(
                lot_id=lot.pk,
                eclosion_id=lot.eclosion_id,
                quantite_alevins=lot.quantite_initiale,
            )
            for lot in Lot.objects.all().iterator()
        ]
    )


def restaurer_origines_uniques(apps, schema_editor):
    Lot = apps.get_model("lots", "Lot")
    LotEclosion = apps.get_model("lots", "LotEclosion")
    eclosions_utilisees = set()

    for lot in Lot.objects.all().iterator():
        origines = list(
            LotEclosion.objects.filter(lot_id=lot.pk).values_list(
                "eclosion_id",
                flat=True,
            )
        )
        if len(origines) != 1 or origines[0] in eclosions_utilisees:
            raise IrreversibleError(
                "La composition actuelle ne peut pas être représentée "
                "par l'ancienne relation lot-éclosion unique."
            )
        lot.eclosion_id = origines[0]
        lot.save(update_fields=["eclosion"])
        eclosions_utilisees.add(origines[0])


class Migration(migrations.Migration):

    dependencies = [
        ("lots", "0003_alter_lot_stade"),
        ("ecloserie", "0002_audit_fields"),
    ]

    operations = [
        migrations.AlterField(
            model_name="lot",
            name="eclosion",
            field=models.OneToOneField(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lot",
                to="ecloserie.eclosion",
            ),
        ),
        migrations.CreateModel(
            name="LotEclosion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("quantite_alevins", models.PositiveIntegerField()),
                (
                    "eclosion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contributions_lots",
                        to="ecloserie.eclosion",
                    ),
                ),
                (
                    "lot",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="contributions_eclosions",
                        to="lots.lot",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("lot", "eclosion"),
                        name="unique_eclosion_par_lot",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(quantite_alevins__gt=0),
                        name="lot_eclosion_quantite_positive",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            migrer_origines_existantes,
            restaurer_origines_uniques,
        ),
        migrations.RemoveField(
            model_name="lot",
            name="eclosion",
        ),
        migrations.AddField(
            model_name="lot",
            name="eclosions",
            field=models.ManyToManyField(
                related_name="lots",
                through="lots.LotEclosion",
                to="ecloserie.eclosion",
            ),
        ),
    ]
