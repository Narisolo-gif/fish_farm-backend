from decimal import Decimal

from django.db.models import Q
from django.utils.dateparse import parse_date

from django.db.models.deletion import ProtectedError

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.bassins.models import Bassin
from apps.core.permissions import PermissionMatrice

from .models import ConsommationProvende, Provende, TypeProvende
from .serializers import (
    AnnulationConsommationSerializer,
    ConsommationProvendeSerializer,
    PeriodeConsommationSerializer,
    ProvendeSerializer,
    TypeProvendeSerializer,
)
from .services import (
    annuler_distribution,
    cumul_par_cible,
    enregistrer_periode,
    jours_manquants,
    total_journalier,
)


class ProvendeViewSet(viewsets.ModelViewSet):
    """API CRUD des provendes."""

    ressource = "provendes"
    permission_classes = [PermissionMatrice]

    queryset = Provende.objects.select_related("type_provende").all()
    serializer_class = ProvendeSerializer

    def perform_destroy(self, instance):
        """Transforme une suppression protégée en erreur API contrôlée."""

        try:
            instance.delete()
        except ProtectedError as exc:
            raise ValidationError({
                "detail": (
                    "Cette provende est utilisée par un traitement "
                    "et ne peut pas être supprimée."
                )
            }) from exc


class TypeProvendeViewSet(viewsets.ModelViewSet):
    """API CRUD des types de provende."""

    ressource = "types_provende"
    permission_classes = [PermissionMatrice]

    queryset = TypeProvende.objects.all()
    serializer_class = TypeProvendeSerializer

    def perform_destroy(self, instance):
        """Empêche la suppression d'un type encore référencé."""

        try:
            instance.delete()
        except ProtectedError as exc:
            raise ValidationError({
                "detail": (
                    "Ce type de provende est associé à une ou plusieurs "
                    "provendes et ne peut pas être supprimé."
                )
            }) from exc


class ConsommationProvendeViewSet(viewsets.ModelViewSet):

    ressource = "consommations_provende"
    permission_classes = [PermissionMatrice]
    queryset = ConsommationProvende.objects.select_related(
        "bassin",
        "hapa",
        "provende",
        "provende__type_provende",
        "utilisateur",
        "annulee_par",
    ).all()
    serializer_class = ConsommationProvendeSerializer
    http_method_names = ["get", "post", "head", "options"]

    @staticmethod
    def _dates_periode(params, *, max_days=None):
        date_min_value = params.get("date_min")
        date_max_value = params.get("date_max")
        if not date_min_value:
            raise ValidationError({"date_min": "Ce paramètre est obligatoire."})
        if not date_max_value:
            raise ValidationError({"date_max": "Ce paramètre est obligatoire."})

        date_min = parse_date(date_min_value)
        date_max = parse_date(date_max_value)
        if date_min is None:
            raise ValidationError({
                "date_min": "Format invalide. Utilisez YYYY-MM-DD."
            })
        if date_max is None:
            raise ValidationError({
                "date_max": "Format invalide. Utilisez YYYY-MM-DD."
            })
        if date_max < date_min:
            raise ValidationError({
                "date_max": "La date de fin doit être égale ou postérieure à la date de début."
            })
        if max_days is not None and (date_max - date_min).days + 1 > max_days:
            raise ValidationError({
                "date_max": f"La période ne peut pas dépasser {max_days} jours."
            })
        return date_min, date_max

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params

        bassin_id = params.get("bassin")
        if bassin_id:
            if not bassin_id.isdigit():
                raise ValidationError({"bassin": "Identifiant de bassin invalide."})
            queryset = queryset.filter(bassin_id=bassin_id)

        hapa_id = params.get("hapa")
        if hapa_id:
            if not hapa_id.isdigit():
                raise ValidationError({"hapa": "Identifiant de hapa invalide."})
            queryset = queryset.filter(hapa_id=hapa_id)

        provende_id = params.get("provende")
        if provende_id:
            if not provende_id.isdigit():
                raise ValidationError({"provende": "Identifiant de provende invalide."})
            queryset = queryset.filter(provende_id=provende_id)

        type_value = params.get("type_provende")
        if type_value:
            type_labels = {
                code.lower(): code
                for code, _ in TypeProvende.Type.choices
            }
            type_labels.update({
                label.lower(): code
                for code, label in TypeProvende.Type.choices
            })
            type_code = type_labels.get(type_value.lower())
            if type_code is None:
                raise ValidationError({"type_provende": "Type de provende inconnu."})
            queryset = queryset.filter(provende__type_provende__type=type_code)

        statut = params.get("statut")
        if statut:
            if statut not in ConsommationProvende.Statut.values:
                raise ValidationError({"statut": "Statut de consommation inconnu."})
            queryset = queryset.filter(statut=statut)

        date_min_value = params.get("date_min")
        date_max_value = params.get("date_max")
        date_min = parse_date(date_min_value) if date_min_value else None
        date_max = parse_date(date_max_value) if date_max_value else None
        if date_min_value and date_min is None:
            raise ValidationError({
                "date_min": "Format invalide. Utilisez YYYY-MM-DD."
            })
        if date_max_value and date_max is None:
            raise ValidationError({
                "date_max": "Format invalide. Utilisez YYYY-MM-DD."
            })
        if date_min and date_max and date_max < date_min:
            raise ValidationError({
                "date_max": "La date de fin doit être égale ou postérieure à la date de début."
            })
        # Retour 4 : une saisie est retenue si sa période touche [date_min, date_max].
        if date_min:
            queryset = queryset.filter(date_distribution__date__gte=date_min)
        if date_max:
            queryset = queryset.filter(
                Q(date_debut__lte=date_max)
                | Q(date_debut__isnull=True, date_distribution__date__lte=date_max)
            )
        return queryset.order_by("-date_distribution", "-id")

    @action(detail=False, methods=["get"], url_path="totaux-journaliers")
    def totaux_journaliers(self, request):
        bassin_id = request.query_params.get("bassin")
        if not bassin_id or not bassin_id.isdigit():
            raise ValidationError({"bassin": "Un identifiant de bassin valide est obligatoire."})
        if not Bassin.objects.filter(pk=bassin_id).exists():
            raise ValidationError({"bassin": "Bassin introuvable."})
        hapa_id = request.query_params.get("hapa")
        if hapa_id is not None and not hapa_id.isdigit():
            raise ValidationError({"hapa": "Identifiant de hapa invalide."})
        date_min, date_max = self._dates_periode(request.query_params)
        resultats = total_journalier(
            bassin_id,
            date_min,
            date_max,
            hapa_id=int(hapa_id) if hapa_id else None,
        )
        return Response(
            [
                {
                    **jour,
                    "date": jour["date"].isoformat(),
                }
                for jour in resultats
            ]
        )

    @action(detail=False, methods=["get"], url_path="jours-manquants")
    def jours_manquants_action(self, request):
        bassin_id = request.query_params.get("bassin")
        if not bassin_id or not bassin_id.isdigit():
            raise ValidationError({"bassin": "Un identifiant de bassin valide est obligatoire."})
        if not Bassin.objects.filter(pk=bassin_id).exists():
            raise ValidationError({"bassin": "Bassin introuvable."})
        hapa_id = request.query_params.get("hapa")
        if hapa_id is not None and not hapa_id.isdigit():
            raise ValidationError({"hapa": "Identifiant de hapa invalide."})
        date_min, date_max = self._dates_periode(
            request.query_params,
            max_days=366,
        )
        resultats = jours_manquants(
            bassin_id,
            date_min,
            date_max,
            hapa_id=int(hapa_id) if hapa_id else None,
        )
        if resultats and isinstance(resultats[0], dict):
            return Response([
                {
                    **cible,
                    "jours_manquants": [
                        jour.isoformat()
                        for jour in cible["jours_manquants"]
                    ],
                }
                for cible in resultats
            ])
        return Response([jour.isoformat() for jour in resultats])

    @action(detail=False, methods=["get"], url_path="cumul")
    def cumul(self, request):
        """Total donné depuis l'ouverture du stade du lot présent, par hapa ou pour le bassin."""
        id_bassin = request.query_params.get("id_bassin", "")
        if not id_bassin.isdigit():
            raise ValidationError({"id_bassin": "Un identifiant de bassin valide est obligatoire."})
        bassin = Bassin.objects.filter(pk=id_bassin).first()
        if bassin is None:
            raise ValidationError({"id_bassin": "Bassin introuvable."})
        return Response(cumul_par_cible(bassin))

    @action(detail=False, methods=["post"], url_path="periode")
    def periode(self, request):
        """Provende réellement donnée sur une période, une ligne par hapa (retour 4)."""
        serializer = PeriodeConsommationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donnees = serializer.validated_data
        saisies = enregistrer_periode(
            bassin=donnees["bassin"],
            provende=donnees["provende"],
            date_debut=donnees["date_debut"],
            date_fin=donnees["date_fin"],
            lignes=[
                {"hapa": ligne.get("hapa"), "quantite_kg": Decimal(ligne["quantite_g"]) / 1000}
                for ligne in donnees["lignes"]
            ],
            utilisateur=request.user,
            observation=donnees.get("observation", ""),
        )
        return Response(self.get_serializer(saisies, many=True).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="annuler")
    def annuler(self, request, pk=None):
        serializer = AnnulationConsommationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        distribution = annuler_distribution(
            self.get_object().pk,
            motif=serializer.validated_data["motif"],
            utilisateur=request.user,
        )
        return Response(
            self.get_serializer(distribution).data,
            status=status.HTTP_200_OK,
        )