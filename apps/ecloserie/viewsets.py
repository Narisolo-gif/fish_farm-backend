
from django.db import transaction
from django.db.models import IntegerField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.dateparse import parse_date

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.permissions import PermissionMatrice

from .models import Eclosion
from .serializers import EclosionSerializer


class EclosionViewSet(viewsets.ModelViewSet):
    ressource = "eclosions"
    permission_classes = [PermissionMatrice]
    serializer_class = EclosionSerializer

    queryset = Eclosion.objects.select_related(
        "ponte",
        "ponte__reproduction",
        "ponte__reproduction__bassin",
        "utilisateur",
    ).annotate(
        _quantite_alevins_attribuee=Coalesce(
            Sum("contributions_lots__quantite_alevins"),
            Value(0),
            output_field=IntegerField(),
        )
    )

    def get_queryset(self):
        queryset = super().get_queryset()

        reference_ponte = self.request.query_params.get(
            "reference_ponte"
        )
        date_eclosion = self.request.query_params.get(
            "date_eclosion"
        )

        if reference_ponte:
            queryset = queryset.filter(
                ponte__reference=reference_ponte
            )

        if date_eclosion:
            date_value = parse_date(date_eclosion)

            if date_value is None:
                raise ValidationError({
                    "date_eclosion": (
                        "Format invalide. Utilisez YYYY-MM-DD."
                    )
                })

            queryset = queryset.filter(
                date_eclosion=date_value
            )

        return queryset

    @transaction.atomic
    def perform_create(self, serializer):
        serializer.save(utilisateur=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        eclosion = (
            Eclosion.objects
            .select_for_update()
            .get(pk=serializer.instance.pk)
        )
        quantite = serializer.validated_data.get(
            "quantite_alevins_obtenu",
            eclosion.quantite_alevins_obtenu,
        )
        attribuee = (
            eclosion.contributions_lots
            .aggregate(total=Sum("quantite_alevins"))["total"]
            or 0
        )
        ponte = serializer.validated_data.get("ponte")
        if attribuee and ponte is not None and ponte.pk != eclosion.ponte_id:
            raise ValidationError({
                "reference_ponte": (
                    "La ponte d'une éclosion déjà attribuée à un lot "
                    "ne peut pas être modifiée."
                )
            })
        if quantite < attribuee:
            raise ValidationError({
                "quantite_alevins_obtenu": (
                    "La quantité ne peut pas être inférieure aux alevins "
                    "déjà attribués à des lots."
                )
            })
        serializer.instance = eclosion
        serializer.save()

    @action(
        detail=True,
        methods=["patch"],
        url_path="desactiver",
    )
    @transaction.atomic
    def desactiver(self, request, pk=None):
        eclosion = self.get_object()

        if eclosion.statut == Eclosion.Statut.INACTIF:
            return Response(
                {
                    "detail": "Cette éclosion est déjà inactive."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        eclosion.statut = Eclosion.Statut.INACTIF
        eclosion.save(update_fields=["statut", "updated_at"])

        return Response(
            {
                "detail": "Éclosion désactivée avec succès.",
                "id": eclosion.id,
                "reference": eclosion.reference,
                "statut": eclosion.statut,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="getbyref_pontes",
    )
    def getbyref_pontes(self, request):
        reference_ponte = request.query_params.get(
            "reference_ponte"
        )

        if not reference_ponte:
            raise ValidationError({
                "reference_ponte": (
                    "Ce paramètre est obligatoire."
                )
            })

        queryset = self.get_queryset().filter(
            ponte__reference=reference_ponte
        )

        serializer = self.get_serializer(
            queryset,
            many=True,
        )
        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        url_path="getbydateEclosion",
    )
    def getbydateEclosion(self, request):
        date_eclosion = request.query_params.get(
            "date_eclosion"
        )

        if not date_eclosion:
            raise ValidationError({
                "date_eclosion": (
                    "Ce paramètre est obligatoire."
                )
            })

        date_value = parse_date(date_eclosion)

        if date_value is None:
            raise ValidationError({
                "date_eclosion": (
                    "Format invalide. Utilisez YYYY-MM-DD."
                )
            })

        queryset = self.get_queryset().filter(
            date_eclosion=date_value
        )

        serializer = self.get_serializer(
            queryset,
            many=True,
        )
        return Response(serializer.data)
