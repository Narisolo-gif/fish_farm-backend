
from django.utils import timezone
from rest_framework import serializers

from apps.ecloserie.models import Eclosion

from .models import Lot, LotEclosion


class LotEclosionSerializer(serializers.ModelSerializer):
    id_eclosion = serializers.PrimaryKeyRelatedField(
        source="eclosion",
        queryset=Eclosion.objects.select_related(
            "ponte",
            "ponte__reproduction",
        ).all(),
    )
    reference_eclosion = serializers.CharField(
        source="eclosion.reference",
        read_only=True,
    )
    class Meta:
        model = LotEclosion
        fields = [
            "id_eclosion",
            "reference_eclosion",
            "quantite_alevins",
        ]
        extra_kwargs = {
            "quantite_alevins": {"min_value": 1},
        }


class LotSerializer(serializers.ModelSerializer):
    id_eclosion = serializers.PrimaryKeyRelatedField(
        write_only=True,
        required=False,
        queryset=Eclosion.objects.select_related(
            "ponte",
            "ponte__reproduction",
        ).all(),
    )
    eclosions = LotEclosionSerializer(
        source="contributions_eclosions",
        many=True,
        required=False,
    )
    reference_eclosion = serializers.SerializerMethodField()

    espece = serializers.CharField(read_only=True)
    quantite_initiale = serializers.IntegerField(read_only=True)

    id_utilisateur_createur = serializers.IntegerField(
        source="utilisateur_createur_id",
        read_only=True,
    )

    class Meta:
        model = Lot
        fields = [
            "id",
            "reference",
            "id_eclosion",
            "reference_eclosion",
            "eclosions",
            "date_creation",
            "espece",
            "id_utilisateur_createur",
            "quantite_initiale",
            "parcours_production",
            "stade",
            "observations",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "espece",
            "id_utilisateur_createur",
            "quantite_initiale",
            "stade",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        instance = self.instance
        contributions = attrs.get("contributions_eclosions")
        eclosion_legacy = attrs.get("id_eclosion")

        if instance and instance.stade == Lot.Stade.CLOTUREE:
            raise serializers.ValidationError(
                "Un lot clôturé ne peut plus être modifié."
            )

        if instance and contributions is not None:
            ids = [item["eclosion"].pk for item in contributions]
            if len(ids) != len(set(ids)):
                raise serializers.ValidationError({
                    "eclosions": "Une éclosion ne peut apparaître qu'une fois."
                })
            existantes = {
                contribution.eclosion_id: contribution.quantite_alevins
                for contribution in instance.contributions_eclosions.all()
            }
            nouvelles = {
                contribution["eclosion"].pk: contribution["quantite_alevins"]
                for contribution in contributions
            }
            if nouvelles != existantes:
                raise serializers.ValidationError({
                    "eclosions": "La composition d'un lot ne peut pas être modifiée."
                })
            attrs.pop("contributions_eclosions")

        if instance and eclosion_legacy is not None:
            if (
                instance.contributions_eclosions.count() != 1
                or instance.contributions_eclosions.get().eclosion_id
                != eclosion_legacy.pk
            ):
                raise serializers.ValidationError({
                    "id_eclosion": "La composition d'un lot ne peut pas être modifiée."
                })
            attrs.pop("id_eclosion")

        if contributions is not None and eclosion_legacy is not None:
            raise serializers.ValidationError({
                "eclosions": "Utilisez soit eclosions, soit id_eclosion."
            })

        if not instance and contributions is not None:
            if not contributions:
                raise serializers.ValidationError({
                    "eclosions": "Au moins une éclosion doit être indiquée."
                })
            ids = [item["eclosion"].pk for item in contributions]
            if len(ids) != len(set(ids)):
                raise serializers.ValidationError({
                    "eclosions": "Une éclosion ne peut apparaître qu'une fois."
                })

        if not instance and contributions is None and eclosion_legacy is None:
            raise serializers.ValidationError({
                "eclosions": "Au moins une éclosion doit être indiquée."
            })

        # Le parcours est défini à la création et ne change plus ensuite.
        if instance and "parcours_production" in attrs:
            if (
                attrs["parcours_production"]
                != instance.parcours_production
            ):
                raise serializers.ValidationError({
                    "parcours_production": (
                        "Le parcours de production ne peut pas être "
                        "modifié après la création du lot."
                    )
                })

        date_creation = attrs.get(
            "date_creation",
            instance.date_creation if instance else None,
        )

        if date_creation is not None and timezone.is_naive(date_creation):
            attrs["date_creation"] = timezone.make_aware(
                date_creation,
                timezone.get_current_timezone(),
            )

        return attrs

    def create(self, validated_data):
        from .services import creer_lot

        contributions = validated_data.pop("contributions_eclosions", None)
        eclosion_legacy = validated_data.pop("id_eclosion", None)
        utilisateur_createur = validated_data.pop("utilisateur_createur")

        return creer_lot(
            donnees=validated_data,
            contributions=contributions,
            eclosion_legacy=eclosion_legacy,
            utilisateur_createur=utilisateur_createur,
        )

    def get_reference_eclosion(self, lot):
        contributions = list(lot.contributions_eclosions.all())
        if len(contributions) != 1:
            return None
        return contributions[0].eclosion.reference

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        contributions = list(instance.contributions_eclosions.all())
        representation["id_eclosion"] = (
            contributions[0].eclosion_id if len(contributions) == 1 else None
        )
        return representation
