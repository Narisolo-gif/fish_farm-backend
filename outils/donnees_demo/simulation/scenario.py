"""Assemblage du scénario : lots A, B, C, D, H1, H2 → lignes des 15 feuilles.

Module pur. Parcourt les jalons de `scenario_config.LOTS` phase par phase
(traitement, stock, ventes, grossissement), en suivant l'effectif de chaque hapa
ou bassin à partir des mortalités simulées, puis produit l'eau de chaque bassin
pour chaque jour où il est occupé.

Les valeurs sont celles du fichier d'import : libellés de la feuille « Listes »
(« Tilapia », « Clôturé »…), dates `date`, dates-heures locales `datetime`,
cellules vides à `None`.
"""
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..climat import charger
from ..references import charger_references
from ..scenario_config import BASSINS, FIN_DONNEES, FUSEAU, GRAINE, LOTS, echeances_jusqua
from ..schema import FEUILLES
from .biologie import Evenement, Pic, mortalites, poids_journalier, ration_g
from .eau import Episode, simuler_mesures, temperatures_eau

ESPECE = {"TILAPIA": "Tilapia", "CARPE": "Carpe"}
CATEGORIE = {"REPRODUCTION": "Reproduction", "TRAITEMENT": "Traitement", "STOCKS": "Stocks",
             "GROSSISSEMENT": "Grossissement"}
FINALITE = {"GROSSISSEMENT": "Grossissement", "VENTE": "Vente"}
OUVRAGE = {"ETANG": "Étang creusé", "BETON": "Bassin bétonné"}
TYPES_PROVENDE = {  # code -> (libellé, abréviation de référence, remarque)
    "TRAITEMENT": ("Traitement", "TRT", "Aliment poudre 17α-méthyltestostérone 60 mg/kg, 40 % protéines"),
    "DEMARRAGE": ("Démarrage", "DEM", "Miettes 0,5–1 mm, 35 % protéines"),
    "CROISSANCE": ("Croissance", "CRO", "Granulés 2 mm, 30 % protéines"),
    "FINITION": ("Finition", "FIN", "Granulés 3–4 mm, 28 % protéines"),
}
GENITEURS = {"TILAPIA": (10, 30, 0.30), "CARPE": (4, 4, 2.5)}   # mâles, femelles, poids kg
TAUX_OEUFS_ALEVINS = 0.7
POIDS_PHASES = {  # g : (début, fin) par phase ; poids final du grossissement
    "H1": {"stock": (0.05, 10.0), "gro": 320.0},
    "H2": {"trt": (0.01, 0.4), "stock": (0.4, 12.0), "gro": 265.0},
    "D": {"trt": (0.01, 0.4), "stock": (0.4, 15.0), "gro": 255.0},
    "C": {"trt": (0.01, 0.4), "stock": (0.4, 15.0)},
    "B": {"trt": (0.01, 0.4)},
}
# Hypothèse : la table de rationnement vaut pour des bassins sans nourriture naturelle ;
# en étang creusé, la productivité naturelle couvre une partie des besoins. Facteurs
# calés pour un indice de consommation d'environ 1,6 (tilapia) et 1,9 (carpe).
FACTEUR_ETANG = {"TILAPIA": 0.71, "CARPE": 0.63}
PART_HAPA_VENTE = 0.18
PART_PREMIERE_VENTE = 0.6
ECARTS_STOCK = {"H2": (20, "20 alevins non retrouvés lors du transfert vers le stock")}
SURVIE_GROSSISSEMENT = (0.92, 0.94)
BRUIT_PESEE = 0.015
POURCENTAGE_ECHANTILLON = 10
SEUIL_FINITION_G = 100.0
DUREE_MAX_PERIODE_PROVENDE = 7
PICS = {"D": [Pic(date(2026, 11, 29), 0.9, "Manque d'oxygène")]}
EPISODES_EAU = {"BAS-GRO-01": [Episode(datetime(2026, 11, 29, 0, tzinfo=FUSEAU),
                                       datetime(2026, 11, 30, 8, tzinfo=FUSEAU),
                                       {"oxygene": -3.0})]}
PERTES = {  # (lot, phase) -> (hapa ou None, instant, quantité, catégorie, justification)
    ("B", "trt"): ("HAP-TRT-02", datetime(2026, 11, 18, 7, 30, tzinfo=FUSEAU), 35, "Fuite",
                   "Maille du hapa déchirée, réparée le jour même"),
    ("D", "stock"): ("HAP-STK-01", datetime(2026, 4, 20, 7, 30, tzinfo=FUSEAU), 40, "Prédation",
                     "Hérons observés près des hapas, filets de protection renforcés"),
    ("H2", "gro"): (None, datetime(2026, 4, 2, 7, 30, tzinfo=FUSEAU), 40, "Fuite",
                    "Débordement du moine après une forte pluie"),
    ("H1", "gro"): (None, datetime(2026, 4, 12, 7, 30, tzinfo=FUSEAU), 25, "Prédation",
                    "Hérons et martins-pêcheurs observés sur l'étang"),
}
UN_JOUR = timedelta(days=1)
AUJOURDHUI = FIN_DONNEES.date()
DERNIER_JOUR_SAISIE = AUJOURDHUI - UN_JOUR


@dataclass
class Scenario:
    tables: dict
    attendus: dict       # clé de lot -> valeurs attendues à l'écran le 30/11


class _Groupe:
    """Poissons d'un lot dans un compartiment (hapa ou bassin), suivis jour par jour."""

    def __init__(self, initial, evenements=()):
        self.initial = initial
        self.evenements = sorted(evenements, key=lambda e: e.instant)

    def effectif(self, jour):
        return self.initial - sum(e.quantite for e in self.evenements if e.instant.date() <= jour)


def _a(jour, heure):
    return datetime.combine(jour, heure, tzinfo=FUSEAU)


def _repartir_egal(total, parts):
    base = total // parts
    return [base + (1 if i < total % parts else 0) for i in range(parts)]


def _periodes(debut, fin, coupures=()):
    """Périodes consécutives de `debut` à `fin`, ≤ 7 jours, qui se terminent aux `coupures`."""
    periodes, d0 = [], debut
    while d0 <= fin:
        d1 = min(fin, d0 + timedelta(days=DUREE_MAX_PERIODE_PROVENDE - 1))
        prochaines = [c for c in coupures if d0 <= c < d1]
        if prochaines:
            d1 = min(prochaines)
        periodes.append((d0, d1))
        d0 = d1 + UN_JOUR
    return periodes


class _Constructeur:
    def __init__(self, graine, lots=None):
        self.lots = lots or LOTS
        self.rng = random.Random(graine)
        self.refs = charger_references()
        self.climat = charger()
        self.climat_par_jour = {j.jour: j for j in self.climat}
        self.bassins = {b.reference: b for b in BASSINS}
        self.temperatures = {ref: temperatures_eau(b, self.climat) for ref, b in self.bassins.items()}
        self.tables = {feuille: [] for feuille in FEUILLES}
        self.usage_provende = defaultdict(int)
        self.occupations = defaultdict(list)     # bassin -> [(debut, fin, biomasse_kg(jour))]
        self.attendus = {}
        self.reproductions_vues = set()

    def ligne(self, feuille, **valeurs):
        inconnues = set(valeurs) - set(FEUILLES[feuille])
        if inconnues:
            raise KeyError(f"{feuille} : colonnes inconnues {sorted(inconnues)}")
        self.tables[feuille].append({c: valeurs.get(c) for c in FEUILLES[feuille]})

    # --- Référentiel -----------------------------------------------------------

    def bassins_et_hapas(self):
        for b in BASSINS:
            self.ligne("Bassins", reference_bassin=b.reference, nom=b.nom,
                       categorie=CATEGORIE[b.categorie], statut="Actif",
                       superficie_m2=b.superficie_m2, capacite_max_poissons=b.capacite,
                       observation=OUVRAGE[b.type_ouvrage])
            for rang, hapa in enumerate(b.hapas, start=1):
                self.ligne("Hapas", reference_hapa=hapa, reference_bassin=b.reference,
                           nom=f"Hapa {rang}", statut="Actif")

    def provende(self, code, jour, quantite_g):
        _, abreviation, _ = TYPES_PROVENDE[code]
        reference = f"PRV-{jour.year % 100}T{(jour.month - 1) // 3 + 1}-{abreviation}"
        self.usage_provende[(reference, code)] += quantite_g
        return reference

    def provendes(self):
        for (reference, code), quantite_g in sorted(self.usage_provende.items()):
            annee, trimestre = 2000 + int(reference[4:6]), int(reference[7])
            debut_trimestre = date(annee, 3 * trimestre - 2, 1)
            libelle, _, remarque = TYPES_PROVENDE[code]
            self.ligne("Provendes", reference_provende=reference, type_provende=libelle,
                       date_production=debut_trimestre - timedelta(days=7),
                       quantite_produite_kg=math.ceil(quantite_g / 1000 * 1.15),
                       remarques=remarque)

    def distributions(self, bassin, hapa, code, groupe, poids, debut, fin, coupures=(), espece="TILAPIA"):
        facteur = FACTEUR_ETANG[espece] if self.bassins[bassin].type_ouvrage == "ETANG" else 1.0
        for d0, d1 in _periodes(debut, fin, coupures):
            quantite = round(facteur * sum(
                ration_g(espece, poids[j], groupe.effectif(j), self.refs)
                for j in (d0 + timedelta(days=i) for i in range((d1 - d0).days + 1))))
            code_periode = code(poids[d0]) if callable(code) else code
            reference = self.provende(code_periode, d0, quantite)
            self.ligne("Distributions_Provende", reference_bassin=bassin, reference_hapa=hapa,
                       reference_provende=reference, date_debut=d0, date_fin=d1,
                       quantite_g=quantite)

    def evenements(self, bassin, hapa, espece, evenements):
        for e in evenements:
            self.ligne("Mortalites_Pertes", reference_bassin=bassin, reference_hapa=hapa,
                       espece=ESPECE[espece], date_evenement=e.instant, type_evenement=e.type,
                       quantite=e.quantite,
                       cause_mortalite=e.cause if e.type == "Mortalité" else None,
                       categorie_perte=e.categorie, justification=e.justification)

    def perte(self, cle, phase, hapa):
        if (cle, phase) not in PERTES:
            return []
        hapa_perte, instant, quantite, categorie, justification = PERTES[(cle, phase)]
        if hapa_perte != hapa:
            return []
        return [Evenement(instant, "Perte", quantite, categorie=categorie, justification=justification)]

    # --- Naissance --------------------------------------------------------------

    def naissance(self, lot):
        j = lot.jalons
        suffixe = lot.reference_lot.removeprefix("LOT-")
        if lot.reference_reproduction not in self.reproductions_vues:
            self.reproductions_vues.add(lot.reference_reproduction)
            males, femelles, poids_kg = GENITEURS[lot.espece]
            self.ligne("Reproduction", reference_reproduction=lot.reference_reproduction,
                       reference_bassin=lot.bassin_reproduction, espece=ESPECE[lot.espece],
                       date_mise_en_place=j.reproduction,
                       nombre_individus_mis_en_place=males + femelles,
                       dont_males=males, dont_femelles=femelles, date_fin=j.fin_reproduction)
            biomasse = (males + femelles) * poids_kg
            self.occupations[lot.bassin_reproduction].append(
                (j.reproduction, j.fin_reproduction or AUJOURDHUI, lambda _j, b=biomasse: b))
        self.ligne("Ponte", reference_ponte=f"PON-{suffixe}",
                   reference_reproduction=lot.reference_reproduction, date_ponte=j.ponte,
                   **{"quantité_oeufs": int(round(lot.effectif_alevins / TAUX_OEUFS_ALEVINS, -2))})
        self.ligne("Eclosion", reference_eclosion=f"ECL-{suffixe}", reference_ponte=f"PON-{suffixe}",
                   date_eclosion=j.eclosion, nombre_alevins=lot.effectif_alevins)
        if j.creation_lot:
            etape = ("Terminé" if j.cloture else "En grossissement" if j.mise_en_place
                     else "En stock" if j.mise_en_stock else "En traitement"
                     if j.ouverture_traitement else "Créé")
            self.ligne("Lots", reference_lot=lot.reference_lot, reference_eclosion=f"ECL-{suffixe}",
                       espece=ESPECE[lot.espece], quantite_initiale=lot.effectif_alevins,
                       date_creation=j.creation_lot, etape_actuelle=etape)

    # --- Traitement -------------------------------------------------------------

    def traitement(self, lot):
        j = lot.jalons
        if not j.ouverture_traitement:
            return None
        debut, cloture = j.ouverture_traitement, j.cloture_traitement
        fin_croissance = cloture or AUJOURDHUI
        fin_saisies = cloture - UN_JOUR if cloture else DERNIER_JOUR_SAISIE
        poids = poids_journalier(lot.espece, *POIDS_PHASES[lot.cle]["trt"],
                                 self.temperatures["BAS-TRT-01"], debut, fin_croissance, self.refs)
        finaux = {}
        for hapa, initial in zip(lot.hapas_traitement,
                                 _repartir_egal(lot.effectif_alevins, len(lot.hapas_traitement))):
            evenements = mortalites("traitement_hormonal", initial, debut, fin_saisies, self.refs, self.rng)
            evenements += self.perte(lot.cle, "trt", hapa)
            groupe = _Groupe(initial, evenements)
            self.evenements("BAS-TRT-01", hapa, lot.espece, groupe.evenements)
            final = groupe.effectif(fin_saisies) if cloture else None
            finaux[hapa] = final
            self.ligne("Traitements", reference_lot=lot.reference_lot, reference_bassin="BAS-TRT-01",
                       references_hapas=hapa, date_debut=debut, date_fin=cloture,
                       description="Masculinisation à la 17α-méthyltestostérone (60 mg/kg d'aliment), en hapa",
                       effectif_initial=initial, effectif_final=final,
                       statut="Clôturé" if cloture else "En cours")
            self.distributions("BAS-TRT-01", hapa, "TRAITEMENT", groupe, poids, debut + UN_JOUR, fin_saisies)
            self.occupations["BAS-TRT-01"].append(
                (debut, fin_croissance, lambda jour, g=groupe: g.effectif(jour) * poids[jour] / 1000))
            if not cloture:
                self.attendus.setdefault(lot.cle, {})[hapa] = groupe.effectif(DERNIER_JOUR_SAISIE)
        return finaux

    # --- Stock ------------------------------------------------------------------

    def stock(self, lot, finaux):
        j = lot.jalons
        if not j.mise_en_stock:
            return None
        debut, sortie = j.mise_en_stock, j.mise_en_place
        fin_croissance = sortie or AUJOURDHUI
        fin_saisies = sortie - UN_JOUR if sortie else DERNIER_JOUR_SAISIE
        instant = _a(debut, time(17, 30)) if finaux else _a(debut, time(9, 0))
        ecart, justification = ECARTS_STOCK.get(lot.cle, (0, None))
        total = (sum(finaux.values()) if finaux else lot.effectif_alevins) - ecart
        hapas_vente = [h for h, d in lot.hapas_stock.items() if d == "VENTE"]
        hapas_gro = [h for h, d in lot.hapas_stock.items() if d == "GROSSISSEMENT"]
        en_vente = round(total * PART_HAPA_VENTE) if hapas_vente else 0
        repartition = dict(zip(hapas_gro, _repartir_egal(total - en_vente, len(hapas_gro))))
        repartition.update(zip(hapas_vente, _repartir_egal(en_vente, len(hapas_vente) or 1)))
        poids = poids_journalier(lot.espece, *POIDS_PHASES[lot.cle]["stock"],
                                 self.temperatures["BAS-STK-01"], debut, fin_croissance, self.refs)
        groupes_gro = {}
        for rang, (hapa, initial) in enumerate(repartition.items()):
            vente = hapa in hapas_vente
            fin_hapa = j.ventes[-1] - UN_JOUR if vente else fin_saisies
            evenements = mortalites("stock_alevinage", initial, debut, fin_hapa, self.refs, self.rng)
            evenements += self.perte(lot.cle, "stock", hapa)
            groupe = _Groupe(initial, evenements)
            if vente:
                restant = groupe.effectif(j.ventes[0])
                quantites = [round(restant * PART_PREMIERE_VENTE)]
                quantites.append(groupe.effectif(j.ventes[-1]) - quantites[0])
                for jour_vente, quantite in zip(j.ventes, quantites):
                    self.ligne("Sorties_Vente", reference_lot=lot.reference_lot,
                               reference_bassin="BAS-STK-01", reference_hapa=hapa,
                               date_heure_sortie=_a(jour_vente, time(10, 0)), quantite=quantite)
                    groupe.evenements.append(Evenement(_a(jour_vente, time(10, 0)), "Vente", quantite))
                fin_occupation = j.ventes[-1]
            else:
                groupes_gro[hapa] = groupe
                fin_occupation = fin_croissance
            self.evenements("BAS-STK-01", hapa, lot.espece,
                            [e for e in groupe.evenements if e.type != "Vente"])
            self.ligne("Stocks", reference_lot=lot.reference_lot, reference_bassin="BAS-STK-01",
                       reference_hapa=hapa, effectif_entrant=initial, date_mise_en_stock=instant,
                       finalite=FINALITE[lot.hapas_stock[hapa]],
                       justification_ecart=justification if rang == 0 else None)
            self.distributions("BAS-STK-01", hapa, "DEMARRAGE", groupe, poids, debut + UN_JOUR,
                               fin_hapa, espece=lot.espece)
            self.occupations["BAS-STK-01"].append(
                (debut, fin_occupation, lambda jour, g=groupe: g.effectif(jour) * poids[jour] / 1000))
        if not sortie:
            self.attendus[lot.cle] = {
                "poids_30_11": round(poids[AUJOURDHUI], 1),
                "effectif_30_11": sum(g.effectif(AUJOURDHUI) for g in groupes_gro.values()),
            }
        return groupes_gro, poids[fin_croissance]

    # --- Grossissement ----------------------------------------------------------

    def grossissement(self, lot, groupes_stock, poids_sortie):
        j = lot.jalons
        if not j.mise_en_place:
            return
        debut, cloture, bassin = j.mise_en_place, j.cloture, lot.bassin_gro
        fin_croissance = cloture or AUJOURDHUI
        fin_saisies = cloture - UN_JOUR if cloture else DERNIER_JOUR_SAISIE
        initial = sum(g.effectif(debut) for g in groupes_stock.values())
        temperatures = self.temperatures[bassin]
        poids = poids_journalier(lot.espece, poids_sortie, POIDS_PHASES[lot.cle]["gro"],
                                 temperatures, debut, fin_croissance, self.refs)
        evenements = mortalites("grossissement", initial, debut, fin_saisies, self.refs, self.rng,
                                pics=PICS.get(lot.cle, ()), temperatures=temperatures,
                                survie=self.rng.uniform(*SURVIE_GROSSISSEMENT))
        evenements += self.perte(lot.cle, "gro", None)
        groupe = _Groupe(initial, evenements)
        self.evenements(bassin, None, lot.espece, groupe.evenements)

        jours_pesee = [debut] + [debut + timedelta(days=n)
                                 for n in echeances_jusqua((fin_croissance - debut).days)]
        jours_pesee = [jour for jour in jours_pesee if jour <= (cloture or DERNIER_JOUR_SAISIE)]
        if cloture and cloture not in jours_pesee:
            jours_pesee.append(cloture)
        for jour in jours_pesee:
            moyen = poids[jour] * (1 + self.rng.gauss(0, BRUIT_PESEE))
            vivants = initial if jour == debut else groupe.effectif(jour)
            self.pesee(lot.reference_gro, jour, math.ceil(vivants / 10), moyen)

        code = lambda p: "CROISSANCE" if p < SEUIL_FINITION_G else "FINITION"
        franchissement = next((jour for jour in sorted(poids) if poids[jour] >= SEUIL_FINITION_G), None)
        coupures = {jour - UN_JOUR for jour in jours_pesee[1:]}
        if franchissement:
            coupures.add(franchissement - UN_JOUR)
        self.distributions(bassin, None, code, groupe, poids, debut + UN_JOUR, fin_saisies,
                           coupures=coupures, espece=lot.espece)
        self.ligne("Grossissement", reference_lot_grossissement=lot.reference_gro,
                   reference_lot_origine=lot.reference_lot, reference_bassin_stock="BAS-STK-01",
                   references_hapas_origine=";".join(groupes_stock),
                   reference_bassin_grossissement=bassin, espece=ESPECE[lot.espece],
                   date_mise_en_place=_a(debut, time(8, 0)), effectif_initial=initial,
                   statut="Clôturé" if cloture else "Actif", date_cloture=cloture,
                   date_evacuation=j.evacuation)
        self.occupations[bassin].append(
            (debut, fin_croissance, lambda jour: groupe.effectif(jour) * poids[jour] / 1000))
        if not cloture:
            self.attendus[lot.cle] = {
                "poids_30_11": round(poids[AUJOURDHUI], 1),
                "effectif_30_11": groupe.effectif(AUJOURDHUI),
                "jour_de_cycle": (AUJOURDHUI - debut).days,
            }

    def pesee(self, reference, jour, nombre, moyen):
        petits = round(nombre * 0.2)
        classes = (("Petit", petits, 0.75), ("Moyen", nombre - 2 * petits, 1.0), ("Gros", petits, 1.25))
        for classe, n, facteur in classes:
            self.ligne("Pesees", reference_lot_grossissement=reference, date_pesee=jour,
                       classe_taille=classe, nombre_poissons=n,
                       poids_total_g=round(n * moyen * facteur, 1),
                       pourcentage_echantillon=POURCENTAGE_ECHANTILLON)

    # --- Eau ----------------------------------------------------------------------

    def eau(self):
        for reference, occupations in self.occupations.items():
            jours = sorted({debut + timedelta(days=i)
                            for debut, fin, _ in occupations for i in range((fin - debut).days + 1)})
            biomasse = lambda jour, occ=occupations: sum(
                f(jour) for debut, fin, f in occ if debut <= jour <= fin)
            series, serie = [], []
            for jour in jours:
                if serie and jour != serie[-1] + UN_JOUR:
                    series.append(serie)
                    serie = []
                serie.append(jour)
            series.append(serie)
            for serie in series:
                self.tables["Parametres_Environnementaux"] += simuler_mesures(
                    self.bassins[reference], [self.climat_par_jour[j] for j in serie], biomasse,
                    EPISODES_EAU.get(reference, []), self.rng)

    def construire(self):
        self.bassins_et_hapas()
        for lot in self.lots.values():
            self.naissance(lot)
            finaux = self.traitement(lot)
            resultat = self.stock(lot, finaux)
            if resultat:
                self.grossissement(lot, *resultat)
        self.provendes()
        self.eau()
        self.tables["Mortalites_Pertes"].sort(key=lambda e: (e["date_evenement"], e["reference_bassin"]))
        self.tables["Distributions_Provende"].sort(key=lambda d: (d["date_debut"], d["reference_bassin"]))
        return Scenario(self.tables, self.attendus)


def construire_scenario(graine=GRAINE, lots=None):
    """Scénario complet, ou limité aux `lots` donnés (clé -> LotPlan) pour les tests."""
    return _Constructeur(graine, lots).construire()


def construire(graine=GRAINE):
    return construire_scenario(graine).tables
