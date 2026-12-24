
from django.conf import settings
from django.db import models

from apps.ecloserie.models import Eclosion


class Lot(models.Model):
    class Espece(models.TextChoices):
        CARPE = "CARPE", "Carpe"
        TILAPIA = "TILAPIA", "Tilapia"

    class Stade(models.TextChoices):
        CREEE = "CREEE", "Créée"
        EN_TRAITEMENT = "EN_TRAITEMENT", "En traitement"
        EN_STOCK = "EN_STOCK", "En stock"
        EN_GROSSISSEMENT = "EN_GROSSISSEMENT", "En grossissement"
        CLOTUREE = "CLOTUREE", "Clôturée"

    # Définit le parcours de production choisi pour le lot.
    class ParcoursProduction(models.TextChoices):
        TRAITEMENT_REQUIS = "TRAITEMENT_REQUIS", "Traitement requis"
        SANS_TRAITEMENT = "SANS_TRAITEMENT", "Sans traitement"

    reference = models.CharField(
        max_length=100,
        unique=True,
    )
    eclosions = models.ManyToManyField(
        Eclosion,
        through="LotEclosion",
        related_name="lots",
    )
    date_creation = models.DateTimeField()
    espece = models.CharField(
        max_length=20,
        choices=Espece.choices,
    )
    utilisateur_createur = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lots_crees",
    )
    quantite_initiale = models.PositiveIntegerField()

    # Valeur par défaut compatible avec les créations de lots existantes.
    parcours_production = models.CharField(
        max_length=30,
        choices=ParcoursProduction.choices,
        default=ParcoursProduction.TRAITEMENT_REQUIS,
    )

    stade = models.CharField(
        max_length=20,
        choices=Stade.choices,
        default=Stade.CREEE,
    )
    observations = models.TextField(
        blank=True,
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
    )
    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["-date_creation", "-id"]

    def __str__(self):
        return self.reference


class LotEclosion(models.Model):
    lot = models.ForeignKey(
        Lot,
        on_delete=models.CASCADE,
        related_name="contributions_eclosions",
    )
    eclosion = models.ForeignKey(
        Eclosion,
        on_delete=models.PROTECT,
        related_name="contributions_lots",
    )
    quantite_alevins = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["lot", "eclosion"],
                name="unique_eclosion_par_lot",
            ),
            models.CheckConstraint(
                condition=models.Q(quantite_alevins__gt=0),
                name="lot_eclosion_quantite_positive",
            ),
        ]
