from rest_framework import serializers
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bassins.models import Bassin, Hapa

from .calculs import jours_periode
from .models import ConsommationProvende, Provende, TypeProvende
from .services import (
    creer_provende,
    creer_type_provende,
    enregistrer_distribution,
)


class TypeProvendeSerializer(serializers.ModelSerializer):
    """Sérialiseur pour la consultation et la gestion des types."""

    class Meta:
        model = TypeProvende
        fields = ["id", "type"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        # La création passe par le service métier.
        return creer_type_provende(validated_data)


class ProvendeSerializer(serializers.ModelSerializer):
    """Sérialiseur des provendes."""

    # Expose un libellé lisible en plus de l'identifiant du type.
    type_provende_libelle = serializers.CharField(
        source="type_provende.get_type_display",
        read_only=True,
    )

    class Meta:
        model = Provende
        fields = [
            "id",
            "type_provende",
            "type_provende_libelle",
            "reference",
            "date_creation",
            "remarques",
        ]
        read_only_fields = ["id", "type_provende_libelle"]

    def validate_reference(self, value):
        """Vérifie l'unicité de la référence, même en modification."""

        value = value.strip()

        doublons = Provende.objects.filter(reference=value)

        # Exclut l'enregistrement courant lors d'une mise à jour.
        if self.instance:
            doublons = doublons.exclude(pk=self.instance.pk)

        if doublons.exists():
            raise serializers.ValidationError(
                "Cette référence de provende existe déjà."
            )

        return value

    def create(self, validated_data):
        # Centralise la création dans services.py.
        return creer_provende(validated_data)


class ConsommationProvendeSerializer(serializers.ModelSerializer):
    id_bassin = serializers.PrimaryKeyRelatedField(
        source="bassin",
        queryset=Bassin.objects.all(),
    )
    reference_bassin = serializers.CharField(
        source="bassin.reference",
        read_only=True,
    )
    id_hapa = serializers.PrimaryKeyRelatedField(
        source="hapa",
        queryset=Hapa.objects.all(),
        required=False,
        allow_null=True,
    )
    nom_hapa = serializers.CharField(source="hapa.nom", read_only=True, allow_null=True)
    id_provende = serializers.PrimaryKeyRelatedField(
        source="provende",
        queryset=Provende.objects.select_related("type_provende").all(),
    )
    reference_provende = serializers.CharField(
        source="provende.reference",
        read_only=True,
    )
    type_provende = serializers.CharField(
        source="provende.type_provende.get_type_display",
        read_only=True,
    )
    id_user = serializers.IntegerField(
        source="utilisateur_id",
        read_only=True,
    )
    # `None` passe au service, qui applique l'heure courante puis la normalise.
    date_distribution = serializers.DateTimeField(
        required=False,
        default=None,
    )
    # Période (retour 4) : la saisie couvre du `date_debut` au `date_fin`.
    date_debut = serializers.SerializerMethodField()
    date_fin = serializers.SerializerMethodField()
    nombre_jours = serializers.SerializerMethodField()
    quantite_g = serializers.SerializerMethodField()

    def get_date_debut(self, instance):
        return jours_periode(instance)[0].isoformat()

    def get_date_fin(self, instance):
        return jours_periode(instance)[1].isoformat()

    def get_nombre_jours(self, instance):
        debut, fin = jours_periode(instance)
        return (fin - debut).days + 1

    def get_quantite_g(self, instance):
        return int((instance.quantite_kg * 1000).to_integral_value())

    class Meta:
        model = ConsommationProvende
        fields = [
            "id",
            "id_bassin",
            "reference_bassin",
            "id_hapa",
            "nom_hapa",
            "id_provende",
            "reference_provende",
            "type_provende",
            "date_debut",
            "date_fin",
            "nombre_jours",
            "date_distribution",
            "quantite_kg",
            "quantite_g",
            "observation",
            "statut",
            "motif_annulation",
            "annulee_le",
            "id_user",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "reference_bassin",
            "reference_provende",
            "type_provende",
            "statut",
            "motif_annulation",
            "annulee_le",
            "id_user",
            "created_at",
        ]
        extra_kwargs = {
            "quantite_kg": {"min_value": 0},
            "observation": {"required": False, "allow_blank": True},
        }
        # DRF transforme les UniqueConstraint en validateurs qui rendent `id_hapa`
        # obligatoire ; l'unicité est déjà contrôlée par enregistrer_distribution.
        validators = []

    def validate_date_distribution(self, value):
        if value is not None and timezone.is_naive(value):
            raise ValidationError(
                "Fournissez une date ISO 8601 avec fuseau horaire."
            )
        return value

    def create(self, validated_data):
        return enregistrer_distribution(
            validated_data,
            utilisateur=self.context["request"].user,
        )


class LignePeriodeSerializer(serializers.Serializer):
    id_hapa = serializers.PrimaryKeyRelatedField(
        source="hapa", queryset=Hapa.objects.all(), required=False, allow_null=True,
    )
    # Plafond de la colonne (10 chiffres dont 3 décimales, en kg) : 9 999 999 kg.
    quantite_g = serializers.IntegerField(min_value=0, max_value=9_999_999_999)


class PeriodeConsommationSerializer(serializers.Serializer):
    """Corps de `POST consommations-provende/periode/` : quantités réellement données (grammes)."""

    id_bassin = serializers.PrimaryKeyRelatedField(source="bassin", queryset=Bassin.objects.all())
    id_provende = serializers.PrimaryKeyRelatedField(
        source="provende", queryset=Provende.objects.select_related("type_provende").all(),
    )
    date_debut = serializers.DateField()
    date_fin = serializers.DateField()
    lignes = LignePeriodeSerializer(many=True, allow_empty=False)
    observation = serializers.CharField(required=False, allow_blank=True, default="")


class AnnulationConsommationSerializer(serializers.Serializer):
    motif = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )