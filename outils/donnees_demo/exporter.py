"""Export des tables dans une copie du modèle d'import, relecture, et rapport.

`ecrire` part de `docs/modele_import_pisciculture.xlsx` (jamais modifié) :
- lignes d'exemple supprimées, données écrites feuille par feuille ;
- colonnes et feuilles ajoutées selon le spec § 7, avec le style d'en-tête de leur
  niveau (obligatoire, conditionnel, facultatif) et leur ligne au Dictionnaire ;
- listes déroulantes recréées : le modèle les définit dans une extension Excel
  (`x14`) qu'openpyxl ne sait pas réécrire, elles sont donc relues dans le modèle
  et reposées au format standard.

`lire` est l'inverse exact de `ecrire` ; l'import s'en sert.
"""
import re
import zipfile
from copy import copy
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

from .scenario_config import FUSEAU, LOTS
from .schema import FEUILLES, ORDRE_FEUILLES

RACINE = Path(__file__).resolve().parents[2]
MODELE = RACINE / "docs" / "modele_import_pisciculture.xlsx"
SORTIE = Path(__file__).parent / "sortie" / "donnees_demo_soutenance.xlsx"
RAPPORT = Path(__file__).parent / "sortie" / "rapport_generation.md"
FORMAT_DATE, FORMAT_DATE_HEURE = "yyyy-mm-dd", "yyyy-mm-dd hh:mm"
LARGEUR_COLONNE = 20

# (feuille, colonne) -> (niveau, type, format, description) ; ajoute ou remplace la ligne.
DICTIONNAIRE = {
    # Le modèle décrit « nombre_oeufs » alors que l'en-tête de la feuille est « quantité_oeufs ».
    ("Ponte", "quantité_oeufs"): ("Facultatif", "Entier", "Nombre entier ≥ 0",
        "Nombre d'œufs (estimation acceptée)."),
    ("Traitements", "references_hapas"): ("Facultatif", "Texte", "Texte libre",
        "Hapa utilisé. Une ligne par hapa : un lot traité dans deux hapas occupe deux lignes."),
    ("Traitements", "effectif_initial"): ("Obligatoire", "Entier", "Nombre entier ≥ 0",
        "Nombre de poissons au début du traitement dans CE hapa."),
    ("Traitements", "effectif_final"): ("Conditionnel", "Entier", "Nombre entier ≥ 0",
        "Effectif de départ du hapa moins les morts et pertes datées. Obligatoire si clôturé."),
    ("Grossissement", "date_evacuation"): ("Conditionnel", "Date", "AAAA-MM-JJ",
        "Date de vidange du bassin après la clôture. Obligatoire si le bassin a été évacué."),
    ("Pesees", "nombre_poissons"): ("Obligatoire", "Entier", "Nombre entier ≥ 0",
        "Nombre de poissons pesés de cette classe. La somme des lignes d'une pesée = taille de l'échantillon."),
    ("Pesees", "pourcentage_echantillon"): ("Obligatoire", "Nombre", "Nombre décimal > 0 et ≤ 100",
        "Part de l'effectif vivant pesée (échantillon), en %."),
    ("Distributions_Provende", "reference_bassin"): ("Obligatoire", "Texte", "Texte libre", "Bassin nourri."),
    ("Distributions_Provende", "reference_hapa"): ("Conditionnel", "Texte", "Texte libre",
        "Hapa nourri. Obligatoire en traitement et en stock."),
    ("Distributions_Provende", "reference_provende"): ("Obligatoire", "Texte", "Texte libre",
        "Lot de provende distribué."),
    ("Distributions_Provende", "date_debut"): ("Obligatoire", "Date", "AAAA-MM-JJ",
        "Premier jour de la période de distribution."),
    ("Distributions_Provende", "date_fin"): ("Obligatoire", "Date", "AAAA-MM-JJ",
        "Dernier jour de la période (31 jours au plus, sans chevauchement pour une même cible et une même provende)."),
    ("Distributions_Provende", "quantite_g"): ("Obligatoire", "Entier", "Nombre entier ≥ 0",
        "Quantité totale distribuée sur la période, en grammes."),
    ("Distributions_Provende", "observation"): ("Facultatif", "Texte", "Texte libre", "Remarque libre."),
    ("Sorties_Vente", "reference_lot"): ("Obligatoire", "Texte", "Texte libre", "Lot vendu."),
    ("Sorties_Vente", "reference_bassin"): ("Obligatoire", "Texte", "Texte libre", "Bassin de stock."),
    ("Sorties_Vente", "reference_hapa"): ("Obligatoire", "Texte", "Texte libre", "Hapa « Vente » prélevé."),
    ("Sorties_Vente", "date_heure_sortie"): ("Obligatoire", "Date-heure", "AAAA-MM-JJ HH:MM",
        "Date et heure de la sortie."),
    ("Sorties_Vente", "quantite"): ("Obligatoire", "Entier", "Nombre entier > 0", "Nombre de poissons vendus."),
    ("Sorties_Vente", "observation"): ("Facultatif", "Texte", "Texte libre", "Remarque libre (ni prix ni acheteur)."),
    ("Parametres_Environnementaux", "reference_bassin"): ("Obligatoire", "Texte", "Texte libre",
        "Bassin où l'eau est prélevée."),
    ("Parametres_Environnementaux", "date_heure_prelevement"): ("Obligatoire", "Date-heure",
        "AAAA-MM-JJ HH:MM", "Date et heure du prélèvement (aube et après-midi)."),
    ("Parametres_Environnementaux", "temperature_eau"): ("Facultatif", "Nombre", "°C", "Température de l'eau."),
    ("Parametres_Environnementaux", "temperature_air"): ("Facultatif", "Nombre", "°C", "Température de l'air."),
    ("Parametres_Environnementaux", "oxygene"): ("Facultatif", "Nombre", "mg/L", "Oxygène dissous."),
    ("Parametres_Environnementaux", "ph"): ("Facultatif", "Nombre", "0 à 14", "pH de l'eau."),
    ("Parametres_Environnementaux", "nitrite"): ("Facultatif", "Nombre", "mg/L", "Nitrite (NO₂)."),
    ("Parametres_Environnementaux", "nitrate"): ("Facultatif", "Nombre", "mg/L", "Nitrate (NO₃)."),
    ("Parametres_Environnementaux", "ammoniac"): ("Facultatif", "Nombre", "mg/L",
        "Ammoniac total ; 0 sous la limite de détection du kit."),
    ("Parametres_Environnementaux", "observation"): ("Facultatif", "Texte", "Texte libre", "Remarque libre."),
}
ORDRE_ANCIEN = "13. Distributions_Provende"
ORDRE_NOUVEAU = "13. Distributions_Provende  →  14. Sorties_Vente  →  15. Parametres_Environnementaux"


# --- Listes déroulantes du modèle ------------------------------------------------

def listes_deroulantes(chemin_modele):
    """{feuille: [(plage, formule)]} des listes déroulantes `x14` du modèle."""
    with zipfile.ZipFile(chemin_modele) as z:
        classeur = z.read("xl/workbook.xml").decode()
        liens = z.read("xl/_rels/workbook.xml.rels").decode()
        cibles = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', liens))
        cibles.update({i: t for t, i in re.findall(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', liens)})
        resultat = {}
        for nom, rid in re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', classeur):
            xml = z.read("xl/" + cibles[rid].lstrip("/").removeprefix("xl/")).decode()
            listes = re.findall(r"<x14:formula1><xm:f>([^<]+)</xm:f></x14:formula1>.*?<xm:sqref>([^<]+)</xm:sqref>",
                                xml, re.S)
            if listes:
                resultat[nom] = [(plage, formule) for formule, plage in listes]
    return resultat


# --- Écriture ----------------------------------------------------------------------

def _valeur_cellule(valeur):
    if isinstance(valeur, datetime):
        return valeur.astimezone(FUSEAU).replace(tzinfo=None), FORMAT_DATE_HEURE
    if isinstance(valeur, date):
        return valeur, FORMAT_DATE
    return valeur, None


def _styles_par_niveau(classeur):
    """Style d'en-tête de chaque niveau (Obligatoire, Conditionnel, Facultatif)."""
    niveaux = {(l[0], l[1]): l[2] for l in classeur["Dictionnaire"].iter_rows(min_row=2, values_only=True) if l[0]}
    styles = {}
    for (feuille, colonne), niveau in niveaux.items():
        if niveau in styles or feuille not in classeur.sheetnames:
            continue
        for cellule in classeur[feuille][1]:
            if cellule.value == colonne:
                styles[niveau] = cellule
    return styles


def _entete(feuille, colonnes, styles, niveaux):
    for rang, colonne in enumerate(colonnes, start=1):
        cellule = feuille.cell(row=1, column=rang, value=colonne)
        source = styles.get(niveaux.get(colonne, "Facultatif"))
        if source is not None:
            cellule._style = copy(source._style)
        largeur = feuille.column_dimensions[cellule.column_letter]
        largeur.width = max(largeur.width or 0, LARGEUR_COLONNE)


def _dictionnaire(classeur):
    feuille = classeur["Dictionnaire"]
    lignes = [list(l) for l in feuille.iter_rows(min_row=2, values_only=True) if l[0]]
    style = [copy(c._style) for c in feuille[2]]
    connues = {(l[0], l[1]): l for l in lignes}
    for (nom, colonne), (niveau, type_, format_, description) in DICTIONNAIRE.items():
        connues[(nom, colonne)] = [nom, colonne, niveau, type_, format_, description]
    ordre = {nom: i for i, nom in enumerate(ORDRE_FEUILLES)}
    rangees = sorted(((nom, colonne) for nom, colonne in connues if colonne in FEUILLES.get(nom, ())),
                     key=lambda c: (ordre[c[0]], FEUILLES[c[0]].index(c[1])))
    feuille.delete_rows(2, feuille.max_row)
    for n, cle in enumerate(rangees, start=2):
        for rang, valeur in enumerate(connues[cle], start=1):
            cellule = feuille.cell(row=n, column=rang, value=valeur)
            if rang <= len(style):
                cellule._style = copy(style[rang - 1])
    return {cle: connues[cle][2] for cle in rangees}


def _lisez_moi(classeur, note):
    feuille = classeur["Lisez-moi"]
    for ligne in feuille.iter_rows():
        for cellule in ligne:
            if isinstance(cellule.value, str) and ORDRE_ANCIEN in cellule.value and "14." not in cellule.value:
                cellule.value = cellule.value.replace(ORDRE_ANCIEN, ORDRE_NOUVEAU)
    feuille.cell(row=feuille.max_row + 2, column=1, value=note)


def ecrire(tables, chemin_modele, chemin_sortie, note=None):
    classeur = load_workbook(chemin_modele)
    styles = _styles_par_niveau(classeur)
    niveaux = _dictionnaire(classeur)
    _lisez_moi(classeur, note or "Données de démonstration simulées : voir rapport_generation.md.")
    listes = listes_deroulantes(chemin_modele)
    precedente = "Distributions_Provende"
    for nom in ORDRE_FEUILLES:
        if nom not in classeur.sheetnames:
            classeur.create_sheet(nom, classeur.sheetnames.index(precedente) + 1)
        precedente = nom
        feuille = classeur[nom]
        if feuille.max_row > 1:
            feuille.delete_rows(2, feuille.max_row)
        niveaux_feuille = {c: niveaux.get((nom, c), "Facultatif") for c in FEUILLES[nom]}
        _entete(feuille, FEUILLES[nom], styles, niveaux_feuille)
        if nom == "Distributions_Provende":
            feuille.data_validations.dataValidation = []
        for plage, formule in listes.get(nom, []):
            validation = DataValidation(type="list", formula1=formule, allow_blank=True,
                                        showErrorMessage=True, errorTitle="Valeur non autorisée",
                                        error="Choisissez une valeur dans la liste déroulante.")
            validation.add(plage)
            feuille.add_data_validation(validation)
        for n, ligne in enumerate(tables.get(nom, []), start=2):
            for rang, colonne in enumerate(FEUILLES[nom], start=1):
                valeur, format_ = _valeur_cellule(ligne[colonne])
                if valeur is None:
                    continue
                cellule = feuille.cell(row=n, column=rang, value=valeur)
                if format_:
                    cellule.number_format = format_
    Path(chemin_sortie).parent.mkdir(parents=True, exist_ok=True)
    classeur.save(chemin_sortie)


# --- Lecture ---------------------------------------------------------------------

def lire(chemin):
    """Tables du fichier (feuille → lignes), valeurs typées comme à l'écriture."""
    classeur = load_workbook(chemin)
    tables = {}
    for nom, colonnes in FEUILLES.items():
        feuille = classeur[nom]
        entete = [c.value for c in feuille[1]][:len(colonnes)]
        if tuple(entete) != colonnes:
            raise ValueError(f"{nom} : en-têtes {entete} différents du schéma {list(colonnes)}")
        lignes = []
        for rangee in feuille.iter_rows(min_row=2, max_col=len(colonnes)):
            if all(c.value in (None, "") for c in rangee):
                continue
            ligne = {}
            for colonne, cellule in zip(colonnes, rangee):
                valeur = cellule.value
                if isinstance(valeur, datetime):
                    valeur = (valeur.replace(tzinfo=FUSEAU) if "h" in cellule.number_format
                              else valeur.date())
                ligne[colonne] = None if valeur == "" else valeur
            lignes.append(ligne)
        tables[nom] = lignes
    return tables


# --- Rapport -------------------------------------------------------------------------

def ecrire_rapport(tables, refs, graine, chemin, attendus=None):
    from .simulation import scenario as constantes

    l = ["# Rapport de génération des données de démonstration", "",
         f"Graine : {graine}. Données arrêtées au 2026-12-01 06:00 (heure de Taolagnaro).", "",
         "## Sources", "", "| Rubrique | Entrée | Statut | Source |", "|---|---|---|---|"]
    for rubrique, entrees in refs.items():
        for nom, entree in entrees.items():
            l.append(f"| {rubrique} | {nom} | {entree['statut']} | {entree['source']} |")
    l += ["", "« publié » : valeur vérifiée sur la source ; « hypothèse » : ordre de grandeur cohérent "
          "avec la source, à confirmer.", "",
          "## Hypothèses de simulation (valeurs simulées, sans source directe)", "",
          f"- Facteur « étang » sur la ration de grossissement : {constantes.FACTEUR_ETANG} "
          "(productivité naturelle de l'étang, IC visé ≈ 1,6 tilapia, ≈ 1,9 carpe).",
          f"- Survie en grossissement tirée entre {constantes.SURVIE_GROSSISSEMENT[0]} et "
          f"{constantes.SURVIE_GROSSISSEMENT[1]}.",
          f"- Part du stock placée en hapa « Vente » : {constantes.PART_HAPA_VENTE:.0%} ; "
          f"première vente : {constantes.PART_PREMIERE_VENTE:.0%} du hapa.",
          f"- Bruit de mesure des pesées : ± {constantes.BRUIT_PESEE:.1%} ; échantillon de "
          f"{constantes.POURCENTAGE_ECHANTILLON} %, classes de taille 20 / 60 / 20 %.",
          "- Paramètres d'eau dérivés du climat réel (inertie, cycle jour/nuit, biomasse) ; "
          "ammoniac et nitrite à 0 sous 0,10 mg/L (limite de détection d'un kit).",
          "- Épisode voulu : oxygène bas à l'aube les 30/11 et 01/12 dans BAS-GRO-01 et pic de "
          "mortalité « Manque d'oxygène » le 30/11 (lot D), pour l'alerte expliquée par l'IA.",
          "- Pertes datées : fuite de hapa (B), prédation par les hérons (D, H1), débordement du "
          "moine (H2).", "",
          "## Volumes par feuille", "", "| Feuille | Lignes |", "|---|---|"]
    l += [f"| {nom} | {len(tables[nom])} |" for nom in ORDRE_FEUILLES]
    l += ["", "## Lots", "", "| Lot | Référence | Espèce | Jalons | Lot de grossissement |",
          "|---|---|---|---|---|"]
    for cle, lot in LOTS.items():
        j = lot.jalons
        jalons = ", ".join(f"{nom} {valeur}" for nom, valeur in (
            ("éclosion", j.eclosion), ("traitement", j.ouverture_traitement),
            ("clôture traitement", j.cloture_traitement), ("stock", j.mise_en_stock),
            ("mise en place", j.mise_en_place), ("clôture", j.cloture)) if valeur)
        l.append(f"| {cle} | {lot.reference_lot} | {lot.espece} | {jalons} | {lot.reference_gro or '—'} |")
    if attendus:
        l += ["", "## Valeurs attendues à l'écran le 01/12", ""]
        for cle, valeurs in attendus.items():
            l.append(f"- {cle} ({LOTS[cle].reference_lot}) : "
                     + ", ".join(f"{nom} = {valeur}" for nom, valeur in valeurs.items()))
    l += ["", "## Étapes filmées (absentes des données)", "",
          "- A : création du lot depuis l'éclosion ECL-2026-T05, ouverture du traitement (HAP-TRT-03, HAP-TRT-04).",
          "- B : perte de fin de cycle, clôture du traitement, mise en stock (HAP-STK-03 et 04 grossissement, HAP-STK-05 vente).",
          "- C : sortie vers BAS-GRO-02 avec pesée initiale.",
          "- D : suivi, explication IA, pesée finale J195, clôture, évacuation.", ""]
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    Path(chemin).write_text("\n".join(l), encoding="utf-8")
