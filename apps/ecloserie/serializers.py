
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from apps.lots.models import LotEclosion
from apps.reproduction.models import Ponte
from .models import Eclosion


class EclosionSerializer(serializers.ModelSerializer):
    id_user = serializers.IntegerField(
        source="utilisateur_id",
        read_only=True,
    )

    reference_ponte = serializers.SlugRelatedField(
        source="ponte",
        slug_field="reference",
        queryset=Ponte.objects.all(),
    )
    quantite_alevins_disponible = serializers.SerializerMethodField()

    class Meta:
        model = Eclosion
        fields = [
            "id",
            "reference",
            "reference_ponte",
            "date_eclosion",
            "quantite_oeufs_eclos",
            "quantite_alevins_obtenu",
            "quantite_alevins_disponible",
            "observation",
            "statut",
            "id_user",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "statut",
            "id_user",
            "created_at",
            "updated_at",
        ]

    def validate_date_eclosion(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError(
                "La date d'éclosion ne peut pas être dans le futur."
            )
        return value

    def validate(self, attrs):
        ponte = attrs.get("ponte")
        if (
            self.instance is not None
            and ponte is not None
            and ponte.pk != self.instance.ponte_id
            and LotEclosion.objects.filter(eclosion=self.instance).exists()
        ):
            raise serializers.ValidationError({
                "reference_ponte": (
                    "La ponte d'une éclosion déjà attribuée à un lot "
                    "ne peut pas être modifiée."
                )
            })
        return attrs

    def get_quantite_alevins_disponible(self, obj):
        attribuee = getattr(obj, "_quantite_alevins_attribuee", None)
        if attribuee is None:
            attribuee = (
                LotEclosion.objects
                .filter(eclosion=obj)
                .aggregate(total=Sum("quantite_alevins"))["total"]
                or 0
            )
        return obj.quantite_alevins_obtenu - attribuee

    def validate_quantite_oeufs_eclos(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError(
                "La quantité d'œufs éclos doit être supérieure à 0."
            )
        return value

    def validate_quantite_alevins_obtenu(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "La quantité d'alevins obtenus doit être supérieure à 0."
            )
        if self.instance is not None:
            attribuee = (
                LotEclosion.objects
                .filter(eclosion=self.instance)
                .aggregate(total=Sum("quantite_alevins"))["total"]
                or 0
            )
            if value < attribuee:
                raise serializers.ValidationError(
                    "La quantité ne peut pas être inférieure aux alevins "
                    "déjà attribués à des lots."
                )
        return value
