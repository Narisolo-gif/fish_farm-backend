"""Calculs purs de la provende saisie par période (retour 4).

Une saisie couvre une période [date_debut, date_fin] ; sa quantité est répartie
à parts égales sur ses jours, au gramme près (le reste va au dernier jour), pour
que tous les lecteurs (ICA, contexte IA, totaux, jours manquants, cumul)
retrouvent des quantités journalières.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

GRAMME = Decimal("0.001")
MAX_JOURS_PERIODE = 31


def repartir_par_jour(date_debut, date_fin, quantite_kg):
    """{jour: kg} : parts égales au gramme, le reste au dernier jour (somme exacte)."""
    nombre_jours = (date_fin - date_debut).days + 1
    grammes = int((Decimal(quantite_kg) / GRAMME).to_integral_value())
    part, reste = divmod(grammes, nombre_jours)
    parts = {}
    for rang in range(nombre_jours):
        jour = date_debut + timedelta(days=rang)
        g = part + (reste if rang == nombre_jours - 1 else 0)
        parts[jour] = (Decimal(g) * GRAMME).quantize(GRAMME)
    return parts


def jours_periode(consommation):
    """(date_debut, date_fin) d'une saisie ; une saisie ancienne couvre un seul jour."""
    fin = timezone.localtime(consommation.date_distribution).date()
    return (consommation.date_debut or fin, fin)


def quantites_par_jour(consommations):
    """Somme, jour par jour, des quantités réparties de plusieurs saisies (kg)."""
    total = defaultdict(Decimal)
    for consommation in consommations:
        debut, fin = jours_periode(consommation)
        for jour, kg in repartir_par_jour(debut, fin, consommation.quantite_kg).items():
            total[jour] += kg
    return total
