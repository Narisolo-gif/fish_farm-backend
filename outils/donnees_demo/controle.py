"""Contrôle de cohérence du fichier de démonstration (règles R01 à R10).

Ne lit que les tables (feuille → lignes), exactement comme elles sortent du fichier
Excel : le même contrôle sert avant l'export et avant l'import. Une liste vide
signifie un fichier conforme.
"""
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .scenario_config import FIN_DONNEES, FUSEAU, LOTS, echeances_jusqua

LONGUEUR_MAX_REFERENCE = 20
DUREE_MAX_PERIODE = 31
SEUILS_VENTE = {"Tilapia": 250, "Carpe": 300}
HEURES_MESURE = (time(6, 0), time(15, 0))
INFINI = datetime.max.replace(tzinfo=FUSEAU)
AUJOURDHUI = FIN_DONNEES.date()

ORIGINES = {  # feuille d'origine -> colonne de référence unique
    "Bassins": "reference_bassin", "Hapas": "reference_hapa", "Provendes": "reference_provende",
    "Reproduction": "reference_reproduction", "Ponte": "reference_ponte",
    "Eclosion": "reference_eclosion", "Lots": "reference_lot",
    "Grossissement": "reference_lot_grossissement",
}
CIBLES = {  # colonne de référence -> feuille où elle doit exister
    "reference_bassin": "Bassins", "reference_bassin_stock": "Bassins",
    "reference_bassin_grossissement": "Bassins", "reference_hapa": "Hapas",
    "references_hapas": "Hapas", "references_hapas_origine": "Hapas",
    "reference_provende": "Provendes", "reference_reproduction": "Reproduction",
    "reference_ponte": "Ponte", "reference_eclosion": "Eclosion", "reference_lot": "Lots",
    "reference_lot_origine": "Lots", "reference_lot_grossissement": "Grossissement",
}


@dataclass(frozen=True)
class Ecart:
    regle: str
    feuille: str
    ligne: int          # numéro de ligne Excel (en-tête = 1)
    message: str


def _a(jour, heure):
    return datetime.combine(jour, heure, tzinfo=FUSEAU)


def _numerotees(tables, feuille):
    return [(rang + 2, ligne) for rang, ligne in enumerate(tables.get(feuille, []))]


class _Controle:
    def __init__(self, tables):
        self.t = tables
        self.ecarts = []
        self.categories = {b["reference_bassin"]: b["categorie"] for b in tables["Bassins"]}
        self.provendes = {p["reference_provende"]: p["type_provende"] for p in tables["Provendes"]}
        self.gro = {g["reference_lot_grossissement"]: g for g in tables["Grossissement"]}
        self.gro_par_origine = {g["reference_lot_origine"]: g for g in tables["Grossissement"]}

    def ecart(self, regle, feuille, ligne, message):
        self.ecarts.append(Ecart(regle, feuille, ligne, f"{regle} : {message}"))

    # R01 ---------------------------------------------------------------------
    def references(self):
        existantes = {}
        for feuille, colonne in ORIGINES.items():
            vues = set()
            for n, ligne in _numerotees(self.t, feuille):
                ref = ligne[colonne]
                if ref in vues:
                    self.ecart("R01", feuille, n, f"référence {ref} en double")
                vues.add(ref)
            existantes[feuille] = vues
        for feuille in self.t:
            for n, ligne in _numerotees(self.t, feuille):
                for colonne, valeur in ligne.items():
                    if colonne not in CIBLES or not valeur:
                        continue
                    for ref in str(valeur).split(";"):
                        if len(ref) > LONGUEUR_MAX_REFERENCE:
                            self.ecart("R01", feuille, n, f"{colonne} « {ref} » dépasse 20 caractères")
                        if ORIGINES.get(feuille) == colonne:
                            continue
                        if ref not in existantes[CIBLES[colonne]]:
                            self.ecart("R01", feuille, n,
                                       f"{colonne} « {ref} » absente de la feuille {CIBLES[colonne]}")

    # R02 ---------------------------------------------------------------------
    def dates(self):
        for feuille in self.t:
            for n, ligne in _numerotees(self.t, feuille):
                for colonne, valeur in ligne.items():
                    if isinstance(valeur, datetime):
                        futur = valeur > FIN_DONNEES
                    elif isinstance(valeur, date):
                        futur = valeur > AUJOURDHUI
                    else:
                        continue
                    if futur:
                        self.ecart("R02", feuille, n, f"{colonne} {valeur} postérieure à {FIN_DONNEES}")
        for n, ligne in _numerotees(self.t, "Distributions_Provende"):
            if ligne["date_fin"] >= AUJOURDHUI:
                self.ecart("R02", "Distributions_Provende", n, "période de provende non terminée avant le 30/11")

    # R03 ---------------------------------------------------------------------
    def occupations_hapas(self):
        """hapa -> [(début, fin, lot)] d'après les traitements, stocks, ventes et sorties."""
        occupations = defaultdict(list)
        for ligne in self.t["Traitements"]:
            fin = _a(ligne["date_fin"], time(17, 0)) if ligne["date_fin"] else INFINI
            occupations[ligne["references_hapas"]].append(
                (_a(ligne["date_debut"], time(8, 0)), fin, ligne["reference_lot"]))
        ventes = defaultdict(list)
        for ligne in self.t["Sorties_Vente"]:
            ventes[(ligne["reference_lot"], ligne["reference_hapa"])].append(ligne["date_heure_sortie"])
        for ligne in self.t["Stocks"]:
            cle = (ligne["reference_lot"], ligne["reference_hapa"])
            gro = self.gro_par_origine.get(ligne["reference_lot"])
            fin = max(ventes[cle]) if ventes[cle] else (gro["date_mise_en_place"] if gro else INFINI)
            occupations[ligne["reference_hapa"]].append((ligne["date_mise_en_stock"], fin, ligne["reference_lot"]))
        return occupations

    def hapas(self):
        for hapa, intervalles in self.occupations_hapas().items():
            intervalles = sorted(intervalles)
            for (d0, f0, lot0), (d1, _f1, lot1) in zip(intervalles, intervalles[1:]):
                if lot0 != lot1 and d1 < f0:
                    self.ecart("R03", "Stocks", 0,
                               f"{hapa} occupé par {lot0} et {lot1} en même temps ({d1:%Y-%m-%d})")

    # R04 / R05 ---------------------------------------------------------------
    def morts(self, bassin, hapa, debut, fin):
        return sum(e["quantite"] for e in self.t["Mortalites_Pertes"]
                   if e["reference_bassin"] == bassin and e["reference_hapa"] == hapa
                   and debut < e["date_evenement"] <= fin)

    def effectifs(self):
        finaux = defaultdict(int)
        for n, ligne in _numerotees(self.t, "Traitements"):
            if ligne["statut"] != "Clôturé":
                continue
            morts = self.morts(ligne["reference_bassin"], ligne["references_hapas"],
                               _a(ligne["date_debut"], time(8, 0)), _a(ligne["date_fin"], time(17, 0)))
            if ligne["effectif_initial"] - morts != ligne["effectif_final"]:
                self.ecart("R04", "Traitements", n,
                           f"{ligne['effectif_initial']} − {morts} morts ≠ {ligne['effectif_final']}")
            finaux[ligne["reference_lot"]] += ligne["effectif_final"]
        quantites = {l["reference_lot"]: l["quantite_initiale"] for l in self.t["Lots"]}
        entrants, justifies, premiere = defaultdict(int), set(), {}
        for n, ligne in _numerotees(self.t, "Stocks"):
            entrants[ligne["reference_lot"]] += ligne["effectif_entrant"]
            premiere.setdefault(ligne["reference_lot"], n)
            if ligne["justification_ecart"]:
                justifies.add(ligne["reference_lot"])
        for lot, entrant in entrants.items():
            attendu = finaux.get(lot, quantites.get(lot))
            if entrant != attendu and lot not in justifies:
                self.ecart("R05", "Stocks", premiere[lot], f"{lot} : {entrant} entrés pour {attendu} sans justification")

    # R06 ---------------------------------------------------------------------
    def provende(self):
        occupations = self.occupations_hapas()
        periodes = defaultdict(list)
        for n, ligne in _numerotees(self.t, "Distributions_Provende"):
            d0, d1 = ligne["date_debut"], ligne["date_fin"]
            bassin, hapa = ligne["reference_bassin"], ligne["reference_hapa"]
            if d1 < d0 or (d1 - d0).days + 1 > DUREE_MAX_PERIODE:
                self.ecart("R06", "Distributions_Provende", n, f"période {d0} → {d1} invalide")
            if self.provendes.get(ligne["reference_provende"]) == "Traitement" \
                    and self.categories.get(bassin) != "Traitement":
                self.ecart("R06", "Distributions_Provende", n, "provende Traitement hors bassin de traitement")
            if hapa:
                stable = any(debut.date() < d0 and d1 < fin.date() for debut, fin, _ in occupations[hapa])
            else:
                stable = any(g["reference_bassin_grossissement"] == bassin
                             and g["date_mise_en_place"].date() < d0
                             and d1 < (g["date_cloture"] or AUJOURDHUI)
                             for g in self.t["Grossissement"])
            if not stable:
                self.ecart("R06", "Distributions_Provende", n, f"{bassin} {hapa or ''} : lots changeant pendant {d0} → {d1}")
            periodes[(bassin, hapa, ligne["reference_provende"])].append((d0, d1, n))
        for cle, liste in periodes.items():
            liste.sort()
            for (_a0, f0, _n0), (d1, _f1, n1) in zip(liste, liste[1:]):
                if d1 <= f0:
                    self.ecart("R06", "Distributions_Provende", n1, f"chevauchement de périodes {cle}")

    # R07 / R08 ---------------------------------------------------------------
    def pesees(self):
        groupes = defaultdict(list)
        for n, ligne in _numerotees(self.t, "Pesees"):
            groupes[(ligne["reference_lot_grossissement"], ligne["date_pesee"])].append((n, ligne))
        reference_d = LOTS["D"].reference_gro
        for (reference, jour), lignes in sorted(groupes.items()):
            n = lignes[0][0]
            gro = self.gro.get(reference)
            if gro is None:
                continue
            nombre = sum(l["nombre_poissons"] for _, l in lignes)
            moyen = sum(l["poids_total_g"] for _, l in lignes) / nombre
            entree = gro["date_mise_en_place"]
            j = (jour - entree.date()).days
            if not (j == 0 or j in echeances_jusqua(j) or jour == gro["date_cloture"]):
                self.ecart("R08", "Pesees", n, f"{reference} : pesée hors calendrier (J{j})")
            morts = sum(e["quantite"] for e in self.t["Mortalites_Pertes"]
                        if e["reference_bassin"] == gro["reference_bassin_grossissement"]
                        and e["reference_hapa"] is None and e["espece"] == gro["espece"]
                        and entree < e["date_evenement"] <= _a(jour, time(10, 0)))
            vivants = gro["effectif_initial"] - morts
            if nombre < math.ceil(vivants / 10):
                self.ecart("R08", "Pesees", n, f"{reference} : échantillon {nombre} < 10 % de {vivants}")
            if any(l["pourcentage_echantillon"] != 10 for _, l in lignes):
                self.ecart("R08", "Pesees", n, f"{reference} : pourcentage d'échantillon différent de 10")
            seuil = SEUILS_VENTE[gro["espece"]]
            if reference == reference_d and moyen >= seuil:
                self.ecart("R07", "Pesees", n, f"D atteint {moyen:.1f} g le {jour} : seuil atteint avant le 30/11")
            if jour == gro["date_cloture"] and moyen < seuil:
                self.ecart("R07", "Pesees", n, f"{reference} clôturé à {moyen:.1f} g < {seuil} g")

    # R09 ---------------------------------------------------------------------
    def jours_occupes(self):
        jours = defaultdict(set)

        def ajouter(bassin, debut, fin):
            for i in range((fin - debut).days + 1):
                jours[bassin].add(debut + timedelta(days=i))

        for ligne in self.t["Reproduction"]:
            ajouter(ligne["reference_bassin"], ligne["date_mise_en_place"], ligne["date_fin"] or AUJOURDHUI)
        bassin_du_hapa = {h["reference_hapa"]: h["reference_bassin"] for h in self.t["Hapas"]}
        for hapa, intervalles in self.occupations_hapas().items():
            for debut, fin, _ in intervalles:
                ajouter(bassin_du_hapa[hapa], debut.date(), AUJOURDHUI if fin == INFINI else fin.date())
        for g in self.t["Grossissement"]:
            ajouter(g["reference_bassin_grossissement"], g["date_mise_en_place"].date(),
                    g["date_cloture"] or AUJOURDHUI)
        return jours

    def eau(self):
        mesures = {(m["reference_bassin"], m["date_heure_prelevement"])
                   for m in self.t["Parametres_Environnementaux"]}
        for bassin, jours in sorted(self.jours_occupes().items()):
            for jour in sorted(jours):
                for heure in HEURES_MESURE:
                    instant = _a(jour, heure)
                    if instant <= FIN_DONNEES and (bassin, instant) not in mesures:
                        self.ecart("R09", "Parametres_Environnementaux", 0,
                                   f"{bassin} : mesure de {instant:%Y-%m-%d %H:%M} manquante")

    # R10 ---------------------------------------------------------------------
    def evacuation_h2(self):
        g = self.gro.get(LOTS["H2"].reference_gro)
        if g is None or not g["date_evacuation"] or g["date_evacuation"] >= AUJOURDHUI:
            self.ecart("R10", "Grossissement", 0, "H2 n'est pas évacué avant le 30/11 (BAS-GRO-02 non libre pour C)")

    def tout(self):
        for regle in (self.references, self.dates, self.hapas, self.effectifs, self.provende,
                      self.pesees, self.eau, self.evacuation_h2):
            regle()
        return self.ecarts


def controler(tables):
    """Liste des écarts aux règles R01 à R10 ; vide si le fichier est conforme."""
    return _Controle(tables).tout()
