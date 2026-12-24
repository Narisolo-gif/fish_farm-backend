from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from . import seuils as regles_seuils


class SeuilAlerte(models.Model):
    """Un seuil d'alerte : une règle, un groupe d'espèces, un stade, un niveau.

    Les valeurs initiales sont PROVISOIRES (rapport « Seuils alerte ferme
    piscicole Anosy », migration 0002) ; elles se modifient dans l'admin, sans
    toucher au code. Chaque modification est tracée par le journal de l'admin
    (auteur, date, champs modifiés). Le groupe MIXTE n'est pas stocké : il est
    calculé (valeur la plus prudente des deux espèces).
    """

    class Regle(models.TextChoices):
        OXYGENE = "OXYGENE", "Oxygène dissous bas"
        TEMPERATURE_HAUTE = "TEMPERATURE_HAUTE", "Température de l'eau élevée"
        TEMPERATURE_BASSE = "TEMPERATURE_BASSE", "Température de l'eau basse"
        MORTALITE_JOUR = "MORTALITE_JOUR", "Mortalité du jour"
        MORTALITE_GLISSANTE = "MORTALITE_GLISSANTE", "Mortalité sur fenêtre glissante"
        MORTALITE_CYCLE = "MORTALITE_CYCLE", "Mortalité cumulée du cycle"
        MORTALITE_APRES_TRANSFERT = (
            "MORTALITE_APRES_TRANSFERT", "Mortalité après la mise en place"
        )
        AMMONIAC = "AMMONIAC", "Ammoniac (azote ammoniacal total) élevé"
        AMMONIAC_TOXIQUE = "AMMONIAC_TOXIQUE", "Ammoniac toxique (NH3 estimé) élevé"
        NITRITE = "NITRITE", "Nitrite élevé"
        NITRATE = "NITRATE", "Nitrate élevé"

    class GroupeEspeces(models.TextChoices):
        TILAPIA = regles_seuils.TILAPIA, "Tilapia (générique)"
        CARPE = regles_seuils.CARPE, "Carpe"

    class Stade(models.TextChoices):
        ALEVINAGE = "ALEVINAGE", "Alevinage"
        GROSSISSEMENT = "GROSSISSEMENT", "Grossissement"
        GENITEURS = "GENITEURS", "Géniteurs"

    class Niveau(models.TextChoices):
        # Mêmes valeurs que le `niveau` des alertes.
        ATTENTION = "attention", "Attention"
        CRITIQUE = "critique", "Critique"

    class Comparaison(models.TextChoices):
        INFERIEUR = regles_seuils.INFERIEUR, "< (strictement inférieur)"
        SUPERIEUR_OU_EGAL = regles_seuils.SUPERIEUR_OU_EGAL, "≥ (supérieur ou égal)"
        SUPERIEUR = regles_seuils.SUPERIEUR, "> (strictement supérieur)"

    class Statut(models.TextChoices):
        PROVISOIRE = "PROVISOIRE", "Provisoire"
        VALIDE = "VALIDE", "Validé"

    regle = models.CharField(max_length=30, choices=Regle.choices)
    groupe_especes = models.CharField(max_length=20, choices=GroupeEspeces.choices)
    stade = models.CharField(max_length=20, choices=Stade.choices)
    niveau = models.CharField(max_length=20, choices=Niveau.choices)
    comparaison = models.CharField(max_length=2, choices=Comparaison.choices)
    valeur = models.DecimalField(max_digits=8, decimal_places=3)
    nombre_minimal = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Mortalité : nombre minimal de morts pour déclencher (ex. 5).",
    )
    fenetre_jours = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Mortalité glissante ou après mise en place : durée de la fenêtre.",
    )
    persistance_jours = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Mortalité du jour ou glissante : l'alerte reste affichée tant qu'un "
            "des N derniers jours a franchi le seuil."
        ),
    )
    source = models.CharField(max_length=255)
    justification = models.TextField(blank=True, default="")
    statut = models.CharField(
        max_length=20,
        choices=Statut.choices,
        default=Statut.PROVISOIRE,
    )
    valide_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="seuils_alerte_valides",
        null=True,
        blank=True,
    )
    date_validation = models.DateField(null=True, blank=True)
    date_revue = models.DateField(
        null=True,
        blank=True,
        help_text="Date prévue de la prochaine revue du seuil.",
    )
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["regle", "stade", "groupe_especes", "niveau"]
        verbose_name = "Seuil d'alerte"
        verbose_name_plural = "Seuils d'alerte"
        constraints = [
            models.UniqueConstraint(
                fields=["regle", "groupe_especes", "stade", "niveau"],
                name="seuil_alerte_unique_par_regle_groupe_stade_niveau",
            ),
            models.CheckConstraint(
                check=models.Q(valeur__gte=0),
                name="seuil_alerte_valeur_positive",
            ),
            # Un seuil validé dit toujours qui l'a validé et quand.
            models.CheckConstraint(
                check=(
                    ~models.Q(statut="VALIDE")
                    | models.Q(valide_par__isnull=False, date_validation__isnull=False)
                ),
                name="seuil_alerte_validation_tracee",
            ),
        ]

    def __str__(self):
        return (
            f"{self.get_regle_display()} – {self.groupe_especes} – {self.stade} – "
            f"{self.niveau} : {self.get_comparaison_symbole()} {self.valeur} {self.unite}"
        )

    @property
    def unite(self):
        return regles_seuils.UNITES[self.regle]

    def get_comparaison_symbole(self):
        return regles_seuils.SYMBOLES.get(self.comparaison, self.comparaison)

    def en_seuil(self):
        """Objet pur `Seuil` utilisé par les calculs d'alerte."""
        return regles_seuils.Seuil(
            regle=self.regle,
            niveau=self.niveau,
            comparaison=self.comparaison,
            valeur=self.valeur,
            statut=self.statut,
            source=self.source,
            nombre_minimal=self.nombre_minimal,
            fenetre_jours=self.fenetre_jours,
            persistance_jours=self.persistance_jours,
        )

    def clean(self):
        """Contrôles de cohérence pour la saisie dans l'admin."""
        erreurs = {}
        minimum = self.regle in regles_seuils.REGLES_MINIMUM
        if minimum and self.comparaison != self.Comparaison.INFERIEUR:
            erreurs["comparaison"] = "Cette règle se déclenche sous le seuil : utilisez « < »."
        if not minimum and self.comparaison == self.Comparaison.INFERIEUR:
            erreurs["comparaison"] = "Cette règle se déclenche au-dessus du seuil : utilisez « ≥ » ou « > »."
        if self.regle in (self.Regle.MORTALITE_GLISSANTE, self.Regle.MORTALITE_APRES_TRANSFERT):
            if not self.fenetre_jours:
                erreurs["fenetre_jours"] = "Indiquez la durée de la fenêtre (en jours)."
        if self.statut == self.Statut.VALIDE and (
            self.valide_par_id is None or self.date_validation is None
        ):
            erreurs["statut"] = "Un seuil validé exige « validé par » et la date de validation."
        erreurs.update(self._controle_ordre_des_niveaux())
        if erreurs:
            raise ValidationError(erreurs)

    def _controle_ordre_des_niveaux(self):
        """Le seuil critique doit être plus sévère que le seuil d'attention."""
        if not self.regle or self.valeur is None:
            return {}
        autre_niveau = (
            self.Niveau.ATTENTION if self.niveau == self.Niveau.CRITIQUE else self.Niveau.CRITIQUE
        )
        autre = (
            SeuilAlerte.objects.filter(
                regle=self.regle,
                groupe_especes=self.groupe_especes,
                stade=self.stade,
                niveau=autre_niveau,
            )
            .exclude(pk=self.pk)
            .first()
        )
        if autre is None:
            return {}
        critique, attention = (self, autre) if self.niveau == self.Niveau.CRITIQUE else (autre, self)
        if self.regle in regles_seuils.REGLES_MINIMUM:
            correct = critique.valeur <= attention.valeur
        else:
            correct = critique.valeur >= attention.valeur
        if correct:
            return {}
        return {"valeur": "Le seuil critique doit être plus sévère que le seuil d'attention."}
