"""Configuration du scénario de démonstration (spec § 3).

Toutes les dates clés, les bassins, les hapas et les lots sont ici : décaler le
tournage d'un jour revient à modifier ce seul fichier. Les étapes filmées le
30/11 (création du lot A, clôture du traitement de B, sortie de C, clôture de D)
n'ont volontairement pas de date.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

FUSEAU = ZoneInfo("Indian/Antananarivo")
DEBUT_DONNEES = date(2025, 10, 1)
FIN_DONNEES = datetime(2026, 11, 30, 6, 0, tzinfo=FUSEAU)
GRAINE = 2026

PREMIERES_ECHEANCES_JOURS = (30, 60)
INTERVALLE_PESEE_JOURS = 15


def echeances_jusqua(jour_max):
    """Échéances du calendrier de pesée (J30, J60 puis +15) jusqu'à `jour_max` inclus."""
    echeances = [j for j in PREMIERES_ECHEANCES_JOURS if j <= jour_max]
    jour = PREMIERES_ECHEANCES_JOURS[-1] + INTERVALLE_PESEE_JOURS
    while jour <= jour_max:
        echeances.append(jour)
        jour += INTERVALLE_PESEE_JOURS
    return echeances


@dataclass(frozen=True)
class Bassin:
    reference: str
    nom: str
    categorie: str            # REPRODUCTION | TRAITEMENT | STOCKS | GROSSISSEMENT
    type_ouvrage: str         # ETANG | BETON
    superficie_m2: int
    capacite: int
    hapas: tuple = ()


@dataclass(frozen=True)
class Jalons:
    reproduction: date
    ponte: date
    eclosion: date
    creation_lot: Optional[date] = None
    ouverture_traitement: Optional[date] = None
    cloture_traitement: Optional[date] = None
    mise_en_stock: Optional[date] = None
    ventes: tuple = ()
    mise_en_place: Optional[date] = None
    cloture: Optional[date] = None
    evacuation: Optional[date] = None
    # Désactivation de la reproduction (une seule active par bassin et par espèce).
    fin_reproduction: Optional[date] = None


@dataclass(frozen=True)
class LotPlan:
    cle: str
    espece: str               # TILAPIA | CARPE
    parcours: str             # TRAITEMENT_REQUIS | SANS_TRAITEMENT
    reference_lot: str
    reference_gro: Optional[str]
    reference_reproduction: str
    bassin_reproduction: str
    jalons: Jalons
    effectif_alevins: int
    hapas_traitement: tuple = ()
    hapas_stock: dict = field(default_factory=dict)   # hapa -> GROSSISSEMENT | VENTE
    bassin_gro: Optional[str] = None


def _hapas(prefixe, nombre):
    return tuple(f"{prefixe}-{i:02d}" for i in range(1, nombre + 1))


BASSINS = [
    Bassin("BAS-REP-01", "Étang de reproduction tilapia", "REPRODUCTION", "ETANG", 300, 400),
    Bassin("BAS-REP-02", "Étang de reproduction carpe", "REPRODUCTION", "ETANG", 400, 200),
    Bassin("BAS-TRT-01", "Bassin de traitement", "TRAITEMENT", "BETON", 60, 20000,
           _hapas("HAP-TRT", 4)),
    Bassin("BAS-STK-01", "Bassin de stock", "STOCKS", "BETON", 120, 30000,
           _hapas("HAP-STK", 6)),
    Bassin("BAS-GRO-01", "Étang de grossissement 1", "GROSSISSEMENT", "ETANG", 1500, 9000),
    Bassin("BAS-GRO-02", "Étang de grossissement 2", "GROSSISSEMENT", "ETANG", 1200, 8000),
    Bassin("BAS-GRO-03", "Étang de grossissement 3", "GROSSISSEMENT", "ETANG", 1500, 6000),
]

_TRT_AB = ("HAP-TRT-01", "HAP-TRT-02")
_STK_GRO = {"HAP-STK-01": "GROSSISSEMENT", "HAP-STK-02": "GROSSISSEMENT"}

LOTS = {
    "H1": LotPlan(
        "H1", "CARPE", "SANS_TRAITEMENT", "LOT-2025-C01", "GR-2026-C01", "REP-2025-C01",
        "BAS-REP-02",
        Jalons(reproduction=date(2025, 11, 3), ponte=date(2025, 11, 14),
               eclosion=date(2025, 11, 17), creation_lot=date(2025, 11, 20),
               mise_en_stock=date(2025, 11, 25), mise_en_place=date(2026, 1, 15),
               cloture=date(2026, 11, 15), evacuation=date(2026, 11, 15),
               fin_reproduction=date(2025, 11, 30)),
        effectif_alevins=4500, hapas_stock=dict(_STK_GRO), bassin_gro="BAS-GRO-03",
    ),
    "H2": LotPlan(
        "H2", "TILAPIA", "TRAITEMENT_REQUIS", "LOT-2026-T01", "GR-2026-T01", "REP-2025-T01",
        "BAS-REP-01",
        Jalons(reproduction=date(2025, 12, 1), ponte=date(2025, 12, 28),
               eclosion=date(2026, 1, 2), creation_lot=date(2026, 1, 4),
               ouverture_traitement=date(2026, 1, 8), cloture_traitement=date(2026, 2, 2),
               mise_en_stock=date(2026, 2, 2), mise_en_place=date(2026, 3, 20),
               cloture=date(2026, 11, 5), evacuation=date(2026, 11, 5),
               fin_reproduction=date(2026, 1, 31)),
        effectif_alevins=8000, hapas_traitement=_TRT_AB, hapas_stock=dict(_STK_GRO),
        bassin_gro="BAS-GRO-02",
    ),
    "D": LotPlan(
        "D", "TILAPIA", "TRAITEMENT_REQUIS", "LOT-2026-T02", "GR-2026-T02", "REP-2026-T01",
        "BAS-REP-01",
        Jalons(reproduction=date(2026, 2, 5), ponte=date(2026, 3, 3),
               eclosion=date(2026, 3, 8), creation_lot=date(2026, 3, 9),
               ouverture_traitement=date(2026, 3, 10), cloture_traitement=date(2026, 4, 4),
               mise_en_stock=date(2026, 4, 4),
               ventes=(date(2026, 5, 5), date(2026, 5, 15)),
               mise_en_place=date(2026, 5, 19), fin_reproduction=date(2026, 3, 31)),
        effectif_alevins=8000, hapas_traitement=_TRT_AB,
        hapas_stock={**_STK_GRO, "HAP-STK-03": "VENTE"}, bassin_gro="BAS-GRO-01",
    ),
    "C": LotPlan(
        "C", "TILAPIA", "TRAITEMENT_REQUIS", "LOT-2026-T03", None, "REP-2026-T02",
        "BAS-REP-01",
        Jalons(reproduction=date(2026, 8, 15), ponte=date(2026, 9, 8),
               eclosion=date(2026, 9, 12), creation_lot=date(2026, 9, 13),
               ouverture_traitement=date(2026, 9, 15), cloture_traitement=date(2026, 10, 10),
               mise_en_stock=date(2026, 10, 10), fin_reproduction=date(2026, 9, 30)),
        effectif_alevins=8000, hapas_traitement=_TRT_AB, hapas_stock=dict(_STK_GRO),
        bassin_gro="BAS-GRO-02",
    ),
    # A et B viennent de la même reproduction, encore active le 30/11.
    "B": LotPlan(
        "B", "TILAPIA", "TRAITEMENT_REQUIS", "LOT-2026-T04", None, "REP-2026-T03",
        "BAS-REP-01",
        Jalons(reproduction=date(2026, 10, 12), ponte=date(2026, 10, 28),
               eclosion=date(2026, 11, 1), creation_lot=date(2026, 11, 3),
               ouverture_traitement=date(2026, 11, 5)),
        effectif_alevins=8000, hapas_traitement=_TRT_AB,
        hapas_stock={"HAP-STK-03": "GROSSISSEMENT", "HAP-STK-04": "GROSSISSEMENT",
                     "HAP-STK-05": "VENTE"},
    ),
    "A": LotPlan(
        "A", "TILAPIA", "TRAITEMENT_REQUIS", "LOT-2026-T05", None, "REP-2026-T03",
        "BAS-REP-01",
        Jalons(reproduction=date(2026, 10, 12), ponte=date(2026, 11, 23),
               eclosion=date(2026, 11, 27)),
        effectif_alevins=7000, hapas_traitement=("HAP-TRT-03", "HAP-TRT-04"),
    ),
}
