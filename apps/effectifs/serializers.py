from rest_framework import serializers

from apps.bassins.models import Bassin, Hapa
from apps.lots.models import Lot

from .models import (
    CategoriePerte,
    CauseMortalite,
    EvenementMortalitePerte,
    MouvementEffectif,
    SortieStock,
    SortieStockLigne,
)
from .services import enregistrer_evenement


class MouvementEffectifSerializer(serializers.ModelSerializer):
    reference_bassin = serializers.CharField(
        source="bassin.reference",
        read_only=True,
    )
    reference_hapa = serializers.CharField(
        source="hapa.reference",
        read_only=True,
        allow_null=True,
    )
    id_hapa = serializers.IntegerField(source="hapa_id", read_only=True, allow_null=True)
    nom_hapa = serializers.CharField(source="hapa.nom", read_only=True, allow_null=True)
    reference_lot_origine = serializers.CharField(
        source="lot_origine.reference",
        read_only=True,
    )
    reference_lot_grossissement = serializers.CharField(
        source="lot_grossissement.reference",
        read_only=True,
    )
    saisi_par_username = serializers.CharField(
        source="saisi_par.username",
        read_only=True,
    )

    class Meta:
        model = MouvementEffectif
        fields = [
            "id",
            "bassin",
            "reference_bassin",
            "espece",
            "type_mouvement",
            "sens",
            "quantite",
            "date_evenement",
            "lot_origine",
            "reference_lot_origine",
            "hapa",
            "id_hapa",
            "nom_hapa",
            "reference_hapa",
            "lot_grossissement",
            "reference_lot_grossissement",
            "annule_mouvement",
            "motif_annulation",
            "operation_source_content_type",
            "operation_source_object_id",
            "saisi_par",
            "saisi_par_username",
            "saisi_le",
        ]
        # L'API expose les mouvements en lecture seule ; les créations passent par les opérations métier.
        read_only_fields = fields


class AnnulationMouvementSerializer(serializers.Serializer):
    motif_annulation = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )
    date_annulation = serializers.DateField(
        required=False,
        allow_null=False,
    )

    def validate_date_annulation(self, value):
        from django.utils import timezone

        if value > timezone.localdate():
            raise serializers.ValidationError(
                "La date d’annulation ne peut pas être dans le futur."
            )
        return value


class CauseMortaliteSerializer(serializers.ModelSerializer):
    class Meta:
        model = CauseMortalite
        fields = ["id", "libelle", "actif"]


class CategoriePerteSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriePerte
        fields = ["id", "libelle", "actif"]


class SortieStockLigneSerializer(serializers.ModelSerializer):
    id_hapa = serializers.IntegerField(source="hapa_id", read_only=True)
    nom_hapa = serializers.CharField(source="hapa.nom", read_only=True)

    class Meta:
        model = SortieStockLigne
        fields = ["id_hapa", "nom_hapa", "quantite"]
        read_only_fields = fields


class SortieStockSerializer(serializers.ModelSerializer):
    """Lecture seule : la sortie est écrite par le service de grossissement."""

    id_lot = serializers.IntegerField(source="lot_id", read_only=True)
    reference_lot = serializers.CharField(source="lot.reference", read_only=True)
    id_bassin_destination = serializers.IntegerField(
        source="bassin_destination_id",
        read_only=True,
    )
    reference_bassin_source = serializers.SerializerMethodField()
    id_bassin_source = serializers.SerializerMethodField()
    # Vide pour une vente (pas de bassin de destination).
    reference_bassin_destination = serializers.CharField(
        source="bassin_destination.reference",
        read_only=True,
        allow_null=True,
    )
    id_user = serializers.IntegerField(source="utilisateur_id", read_only=True)
    ecart_effectif = serializers.IntegerField(read_only=True, allow_null=True)
    lignes = SortieStockLigneSerializer(many=True, read_only=True)

    class Meta:
        model = SortieStock
        fields = [
            "id",
            "type_sortie",
            "id_lot",
            "reference_lot",
            "espece",
            "id_bassin_source",
            "id_bassin_destination",
            "reference_bassin_source",
            "reference_bassin_destination",
            "date_sortie",
            "statut",
            "observation",
            "effectif_sortant",
            "effectif_entrant",
            "ecart_effectif",
            "justification_ecart",
            "lignes",
            "id_user",
            "validee_le",
            "annulee_le",
            "motif_annulation",
            "created_at",
        ]
        read_only_fields = fields

    def _hapa_source(self, instance):
        # Une sortie validée a toujours ses lignes ; une ancienne sortie annulée
        # sans ligne (ex-brouillon) n'a pas de bassin source.
        ligne = instance.lignes.select_related("hapa", "hapa__bassin").first()
        return ligne.hapa if ligne is not None else None

    def get_id_bassin_source(self, instance):
        hapa = self._hapa_source(instance)
        return hapa.bassin_id if hapa is not None else None

    def get_reference_bassin_source(self, instance):
        hapa = self._hapa_source(instance)
        return hapa.bassin.reference if hapa is not None else None


class LigneVenteSerializer(serializers.Serializer):
    id_hapa = serializers.PrimaryKeyRelatedField(source="hapa", queryset=Hapa.objects.all())
    quantite = serializers.IntegerField(min_value=1)


class SortieVenteSerializer(serializers.Serializer):
    """Corps de `POST sorties-stock/vente/` : quantités vendues par hapa « vente »."""

    id_lot = serializers.PrimaryKeyRelatedField(source="lot", queryset=Lot.objects.all())
    date_sortie = serializers.DateTimeField(required=False)
    lignes = LigneVenteSerializer(many=True, allow_empty=False)
    observation = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_lignes(self, lignes):
        hapa_ids = [ligne["hapa"].pk for ligne in lignes]
        if len(hapa_ids) != len(set(hapa_ids)):
            raise serializers.ValidationError("Un hapa ne peut être indiqué qu'une seule fois.")
        return lignes


class AnnulationSortieStockSerializer(serializers.Serializer):
    motif = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )


class EvenementMortalitePerteSerializer(serializers.ModelSerializer):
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
    id_cause = serializers.PrimaryKeyRelatedField(
        source="cause_mortalite",
        queryset=CauseMortalite.objects.filter(actif=True),
        required=False,
        allow_null=True,
    )
    libelle_cause = serializers.CharField(
        source="cause_mortalite.libelle",
        read_only=True,
        allow_null=True,
    )
    id_categorie = serializers.PrimaryKeyRelatedField(
        source="categorie_perte",
        queryset=CategoriePerte.objects.filter(actif=True),
        required=False,
        allow_null=True,
    )
    libelle_categorie = serializers.CharField(
        source="categorie_perte.libelle",
        read_only=True,
        allow_null=True,
    )
    id_lot = serializers.IntegerField(
        source="mouvement.lot_origine_id",
        read_only=True,
        allow_null=True,
        help_text="Lot présent dans le hapa (ou le bassin) au moment de la saisie.",
    )
    reference_lot = serializers.CharField(
        source="mouvement.lot_origine.reference",
        read_only=True,
        allow_null=True,
    )
    id_user = serializers.IntegerField(source="utilisateur_id", read_only=True)
    statut = serializers.CharField(read_only=True)
    motif_annulation = serializers.CharField(read_only=True)
    annulee_le = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    date_evenement = serializers.DateTimeField(required=False)

    class Meta:
        model = EvenementMortalitePerte
        fields = [
            "id",
            "type_evenement",
            "id_hapa",
            "id_bassin",
            "reference_bassin",
            "nom_hapa",
            "id_lot",
            "reference_lot",
            "espece",
            "quantite",
            "date_evenement",
            "id_cause",
            "libelle_cause",
            "id_categorie",
            "libelle_categorie",
            "justification",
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
            "nom_hapa",
            "libelle_cause",
            "libelle_categorie",
            "statut",
            "motif_annulation",
            "annulee_le",
            "id_user",
            "created_at",
        ]

    def create(self, validated_data):
        return enregistrer_evenement(
            validated_data=validated_data,
            utilisateur=self.context["request"].user,
        )


class AnnulationEvenementSerializer(serializers.Serializer):
    motif = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )
