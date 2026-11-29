from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import PermissionMatrice

from .models import MiseEnStock
from .serializers import MiseEnStockSerializer
from .services import cloturer_lot_vente, preparer_cloture_vente, supprimer_mise_en_stock


class MiseEnStockViewSet(viewsets.ModelViewSet):
    """API CRUD des mises en stock."""

    ressource = "stocks"
    permission_classes = [PermissionMatrice]

    serializer_class = MiseEnStockSerializer

    queryset = MiseEnStock.objects.select_related(
        "lot",
        "bassin",
        "utilisateur",
        "lot__traitement",
    ).prefetch_related(
        "lignes_hapas__hapa",
    ).order_by(
        "-date_mise_en_stock",
        "-id",
    )

    def perform_destroy(self, instance):
        # Le service sécurise la suppression et la transition du lot.
        supprimer_mise_en_stock(instance.pk)

    @action(detail=True, methods=["get"], url_path="apercu-cloture")
    def apercu_cloture(self, request, pk=None):
        """Boîte de validation de la clôture manuelle d'un lot 100 % vente (lecture seule)."""
        return Response(preparer_cloture_vente(self.get_object()))

    @action(detail=True, methods=["post"], url_path="cloturer")
    def cloturer(self, request, pk=None):
        """Clôture manuelle d'un lot 100 % vente dont les hapas vente sont vides."""
        lot = cloturer_lot_vente(self.get_object().pk)
        return Response(
            {"id_lot": lot.pk, "reference_lot": lot.reference, "stade": lot.stade},
            status=status.HTTP_200_OK,
        )
