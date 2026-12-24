from django.contrib import admin

from .models import SeuilAlerte


@admin.register(SeuilAlerte)
class SeuilAlerteAdmin(admin.ModelAdmin):
    """Modification des seuils sans toucher au code.

    Le journal de l'admin (« Historique » de chaque seuil) garde l'auteur, la
    date et les champs modifiés. Pas de suppression : un seuil supprimé
    ferait disparaître l'alerte sans trace.
    """

    list_display = (
        "regle",
        "groupe_especes",
        "stade",
        "niveau",
        "comparaison_affichee",
        "valeur",
        "unite",
        "nombre_minimal",
        "fenetre_jours",
        "persistance_jours",
        "statut",
        "valide_par",
        "date_validation",
    )
    list_filter = ("regle", "groupe_especes", "stade", "niveau", "statut")
    search_fields = ("source", "justification")
    readonly_fields = ("modifie_le",)

    @admin.display(description="Comparaison")
    def comparaison_affichee(self, obj):
        return obj.get_comparaison_symbole()

    def has_delete_permission(self, request, obj=None):
        return False
