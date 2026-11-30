"""Import du fichier de démonstration par rejeu chronologique, via l'API.

Chaque ligne du fichier devient une saisie de l'API, faite par le rôle qui la ferait
en vrai (Employé sur le terrain, Directeur pour la production). Les vues sont
appelées en interne, comme dans `seed_grossissement` : serializers, services,
signaux, registre et recalcul des indicateurs s'appliquent comme pour une vraie
saisie. Rien n'est écrit directement dans les tables métier.

Les saisies sont triées par date-heure. Avant chacune, l'horloge de Django
(`django.utils.timezone.now`) est réglée sur sa date : les règles « jamais dans le
futur » et « clôture à la date du jour » donnent donc les dates du fichier.
L'horloge n'est simulée que pendant l'import.

    DEMO_MOT_DE_PASSE=… python outils/donnees_demo/importer.py [--essai] <fichier.xlsx>

`--essai` joue tout l'import puis l'annule : la base reste vide.

Sécurités : refus si la base contient déjà un bassin ; contrôle de cohérence du
fichier avant toute écriture ; tout l'import dans une seule transaction (un refus
de l'API annule tout, la base reste vide).
"""
import math
import os
import re
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal
from pathlib import Path
from unittest import mock

if __name__ == "__main__":  # lancement direct : rendre le projet Django importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()

from outils.donnees_demo.controle import controler
from outils.donnees_demo.exporter import lire
from outils.donnees_demo.scenario_config import DEBUT_DONNEES, FUSEAU

CODES = {
    "categorie": {"Reproduction": "REPRODUCTION", "Traitement": "TRAITEMENT", "Stocks": "STOCKS",
                  "Grossissement": "GROSSISSEMENT"},
    "espece": {"Tilapia": "TILAPIA", "Carpe": "CARPE"},
    "finalite": {"Grossissement": "GROSSISSEMENT", "Vente": "VENTE"},
    "type_provende": {"Traitement": "TRAITEMENT", "Démarrage": "DEMARRAGE", "Croissance": "CROISSANCE",
                      "Finition": "FINITION", "Géniteurs": "GENITEURS"},
    "type_evenement": {"Mortalité": "MORTALITE", "Perte": "PERTE"},
}
COMPTES = {  # rôle de saisie -> (identifiant, libellé du rôle)
    "admin": ("admin_fish-farm", "Administrateur"),
    "directeur": ("directeur_fish-farm", "Directeur"),
    "gestionnaire": ("gestionnaire_fish-farm", "Gestionnaire"),
    "employe": ("employe_fish-farm", "Employé"),
}
# Ordre des étapes à instant égal.
RANGS = {nom: rang for rang, nom in enumerate((
    "bassin", "hapa", "provende", "reproduction", "ponte", "eclosion", "lot", "traitement",
    "eau", "mortalite", "provende_periode", "desactivation", "cloture_traitement", "stock",
    "vente", "sortie", "pesee", "cloture", "evacuation"))}
JETON = re.compile(r"\{(\w+):([^}]+)\}")


class ErreurImport(Exception):
    pass


@dataclass(frozen=True)
class Ref:
    """Identifiant d'un objet créé plus tôt dans l'import (type, référence du fichier)."""
    type: str
    reference: str


@dataclass(frozen=True)
class Saisie:
    instant: datetime
    rang: int
    role: str
    methode: str
    chemin: str          # peut contenir des jetons {type:référence}
    corps: dict = field(hash=False)
    cle: object          # (type, référence) sous laquelle ranger l'id créé, ou None
    feuille: str
    ligne: int


def _a(jour, heure):
    return datetime.combine(jour, heure, tzinfo=FUSEAU)


def _iso(valeur):
    return valeur.isoformat()


@contextmanager
def horloge(instant):
    """Règle l'horloge de Django sur `instant` (date-heure avec fuseau)."""
    maintenant = instant.astimezone(dt_timezone.utc)
    with mock.patch("django.utils.timezone.now", return_value=maintenant):
        yield


# --- Planification -----------------------------------------------------------------

def planifier(tables):
    """Saisies de l'API, dans l'ordre chronologique (instant, rang)."""
    saisies = []

    def ajouter(instant, etape, role, methode, chemin, corps, feuille, ligne, cle=None):
        saisies.append(Saisie(instant, RANGS[etape], role, methode, chemin, corps, cle, feuille, ligne))

    numerotees = {f: list(enumerate(lignes, start=2)) for f, lignes in tables.items()}
    debut = _a(DEBUT_DONNEES, time(7, 0))
    bassin_repro = {r["reference_reproduction"]: r["reference_bassin"] for r in tables["Reproduction"]}
    especes_lot = {l["reference_lot"]: CODES["espece"][l["espece"]] for l in tables["Lots"]}
    traites = {t["reference_lot"] for t in tables["Traitements"]}
    types_provende = {p["reference_provende"]: p["type_provende"] for p in tables["Provendes"]}
    gro_par_ref = {g["reference_lot_grossissement"]: g for g in tables["Grossissement"]}

    for n, b in numerotees["Bassins"]:
        ajouter(debut, "bassin", "directeur", "post", "/api/v1/bassins/", {
            "reference": b["reference_bassin"], "categorie": CODES["categorie"][b["categorie"]],
            "capacity": b["capacite_max_poissons"], "statut": "ACTIF",
        }, "Bassins", n, ("bassin", b["reference_bassin"]))
    for n, h in numerotees["Hapas"]:
        ajouter(debut, "hapa", "directeur", "post", f"/api/v1/bassins/{{bassin:{h['reference_bassin']}}}/hapas/", {
            "reference": h["reference_hapa"], "nom": h["nom"] or h["reference_hapa"], "actif": True,
        }, "Hapas", n, ("hapa", h["reference_hapa"]))
    for n, p in numerotees["Provendes"]:
        ajouter(debut, "provende", "directeur", "post", "/api/v1/provende/", {
            "type_provende": Ref("type_provende", CODES["type_provende"][p["type_provende"]]),
            "reference": p["reference_provende"], "date_creation": _iso(p["date_production"]),
            "remarques": p["remarques"] or "",
        }, "Provendes", n, ("provende", p["reference_provende"]))

    for n, r in numerotees["Reproduction"]:
        ajouter(_a(r["date_mise_en_place"], time(8, 0)), "reproduction", "directeur", "post",
                "/api/v1/reproduction/reproductions/", {
                    "reference": r["reference_reproduction"], "bassin": Ref("bassin", r["reference_bassin"]),
                    "espece": CODES["espece"][r["espece"]], "date_ajout": _iso(r["date_mise_en_place"]),
                    "quantite_male": r["dont_males"], "quantite_femelle": r["dont_femelles"],
                }, "Reproduction", n, ("reproduction", r["reference_reproduction"]))
        if r["date_fin"]:
            ajouter(_a(r["date_fin"], time(18, 0)), "desactivation", "directeur", "patch",
                    f"/api/v1/reproduction/reproductions/{{reproduction:{r['reference_reproduction']}}}/desactiver/",
                    {}, "Reproduction", n)
    for n, p in numerotees["Ponte"]:
        ajouter(_a(p["date_ponte"], time(9, 0)), "ponte", "directeur", "post", "/api/v1/reproduction/pontes/", {
            "reference": p["reference_ponte"], "bassin": Ref("bassin", bassin_repro[p["reference_reproduction"]]),
            "date_ponte": _iso(p["date_ponte"]), "quantite_oeuf_obtenu": str(p["quantité_oeufs"]),
        }, "Ponte", n)
    for n, e in numerotees["Eclosion"]:
        ajouter(_a(e["date_eclosion"], time(9, 0)), "eclosion", "directeur", "post", "/api/v1/ecloserie/", {
            "reference": e["reference_eclosion"], "reference_ponte": e["reference_ponte"],
            "date_eclosion": _iso(e["date_eclosion"]),
            "quantite_oeufs_eclos": str(round(e["nombre_alevins"] * 1.1)),
            "quantite_alevins_obtenu": e["nombre_alevins"],
        }, "Eclosion", n, ("eclosion", e["reference_eclosion"]))
    for n, l in numerotees["Lots"]:
        ajouter(_a(l["date_creation"], time(9, 30)), "lot", "directeur", "post", "/api/v1/lots/", {
            "reference": l["reference_lot"], "id_eclosion": Ref("eclosion", l["reference_eclosion"]),
            "date_creation": _iso(_a(l["date_creation"], time(9, 30))),
            "parcours_production": "TRAITEMENT_REQUIS" if l["reference_lot"] in traites else "SANS_TRAITEMENT",
        }, "Lots", n, ("lot", l["reference_lot"]))

    # Traitements : une ligne par hapa, un appel par lot.
    par_lot = defaultdict(list)
    for n, t in numerotees["Traitements"]:
        par_lot[t["reference_lot"]].append((n, t))
    provendes_trt = sorted(ref for ref, type_ in types_provende.items() if type_ == "Traitement")
    for lot, lignes in par_lot.items():
        n, t = lignes[0]
        trimestre = f"PRV-{t['date_debut'].year % 100}T{(t['date_debut'].month - 1) // 3 + 1}-TRT"
        provende = trimestre if trimestre in types_provende else (provendes_trt[0] if provendes_trt else None)
        ajouter(_a(t["date_debut"], time(8, 0)), "traitement", "directeur", "post", "/api/v1/traitement/", {
            "id_lot": Ref("lot", lot), "id_bassin": Ref("bassin", t["reference_bassin"]),
            "id_used_provende": Ref("provende", provende) if provende else None,
            "date_ouverture": _iso(t["date_debut"]),
            "effectif_initial": sum(x["effectif_initial"] for _, x in lignes),
            "hapas": [{"id_hapa": Ref("hapa", x["references_hapas"]), "effectif_initial": x["effectif_initial"]}
                      for _, x in lignes],
            "observation": t["description"] or "",
        }, "Traitements", n, ("traitement", lot))
        if t["date_fin"]:
            ajouter(_a(t["date_fin"], time(17, 0)), "cloture_traitement", "directeur", "post",
                    f"/api/v1/traitement/{{traitement:{lot}}}/cloturer/",
                    {"date_cloture": _iso(t["date_fin"])}, "Traitements", n)

    par_lot = defaultdict(list)
    for n, s in numerotees["Stocks"]:
        par_lot[s["reference_lot"]].append((n, s))
    for lot, lignes in par_lot.items():
        n, s = lignes[0]
        corps = {
            "id_lot": Ref("lot", lot), "id_bassin": Ref("bassin", s["reference_bassin"]),
            "date_mise_en_stock": _iso(s["date_mise_en_stock"]),
            "hapas": [{"id_hapa": Ref("hapa", x["reference_hapa"]), "effectif_entrant": x["effectif_entrant"],
                       "destination": CODES["finalite"][x["finalite"]]} for _, x in lignes],
        }
        justification = next((x["justification_ecart"] for _, x in lignes if x["justification_ecart"]), None)
        if justification:
            corps["justification_ecart"] = justification
        ajouter(s["date_mise_en_stock"], "stock", "directeur", "post", "/api/v1/stocks/", corps, "Stocks", n)

    par_vente = defaultdict(list)
    for n, v in numerotees["Sorties_Vente"]:
        par_vente[(v["reference_lot"], v["date_heure_sortie"])].append((n, v))
    for (lot, instant), lignes in par_vente.items():
        ajouter(instant, "vente", "directeur", "post", "/api/v1/effectifs/sorties-stock/vente/", {
            "id_lot": Ref("lot", lot), "date_sortie": _iso(instant),
            "lignes": [{"id_hapa": Ref("hapa", x["reference_hapa"]), "quantite": x["quantite"]} for _, x in lignes],
            "observation": lignes[0][1]["observation"] or "",
        }, "Sorties_Vente", lignes[0][0])

    pesees = defaultdict(list)
    for n, p in numerotees["Pesees"]:
        pesees[(p["reference_lot_grossissement"], p["date_pesee"])].append((n, p))

    def echantillon(lignes):
        nombre = sum(x["nombre_poissons"] for _, x in lignes)
        poids = Decimal(str(sum(x["poids_total_g"] for _, x in lignes))).quantize(Decimal("0.01"))
        return nombre, str(poids), str(lignes[0][1]["pourcentage_echantillon"])

    for n, g in numerotees["Grossissement"]:
        ref, entree = g["reference_lot_grossissement"], g["date_mise_en_place"]
        p0 = pesees.pop((ref, entree.date()), None)
        if p0 is None:
            raise ErreurImport(f"Grossissement ligne {n} : pas de pesée initiale datée du {entree.date()}.")
        nombre, poids, pourcentage = echantillon(p0)
        ajouter(entree, "sortie", "directeur", "post", "/api/v1/grossissement/lots-grossissement/", {
            "id_lot": Ref("lot", g["reference_lot_origine"]),
            "id_bassin_destination": Ref("bassin", g["reference_bassin_grossissement"]),
            "date_pesee_initiale": _iso(entree.date()), "pourcentage_echantillon": pourcentage,
            "nombre_poissons_peses": nombre, "poids_total_g": poids,
            "date_mise_en_place": _iso(entree.date()), "effectif_entrant": g["effectif_initial"],
            "code": ref, "observation": g["observation"] or "",
        }, "Grossissement", n, ("lot_gro", ref))
        if g["date_cloture"]:
            ajouter(_a(g["date_cloture"], time(16, 0)), "cloture", "directeur", "post",
                    f"/api/v1/grossissement/lots-grossissement/{{lot_gro:{ref}}}/cloturer/",
                    {"observation": g["observation"] or ""}, "Grossissement", n)
        if g["date_evacuation"]:
            ajouter(_a(g["date_evacuation"], time(17, 0)), "evacuation", "directeur", "post",
                    f"/api/v1/grossissement/lots-grossissement/{{lot_gro:{ref}}}/evacuer/", {}, "Grossissement", n)
    for (ref, jour), lignes in pesees.items():
        nombre, poids, pourcentage = echantillon(lignes)
        ajouter(_a(jour, time(10, 0)), "pesee", "employe", "post", "/api/v1/grossissement/pesees/", {
            "id_lot_grossissement": Ref("lot_gro", ref), "date": _iso(jour),
            "nombre_poissons_peses": nombre, "poids_total_g": poids, "pourcentage_echantillon": pourcentage,
        }, "Pesees", lignes[0][0])

    for n, e in numerotees["Mortalites_Pertes"]:
        perte = e["type_evenement"] == "Perte"
        corps = {
            "type_evenement": CODES["type_evenement"][e["type_evenement"]],
            "id_bassin": Ref("bassin", e["reference_bassin"]), "espece": CODES["espece"][e["espece"]],
            "quantite": e["quantite"], "date_evenement": _iso(e["date_evenement"]),
            "observation": e["observation"] or "",
        }
        if e["reference_hapa"]:
            corps["id_hapa"] = Ref("hapa", e["reference_hapa"])
        if perte:
            corps["id_categorie"] = Ref("categorie_perte", e["categorie_perte"])
            corps["justification"] = e["justification"]
        else:
            corps["id_cause"] = Ref("cause", e["cause_mortalite"])
        ajouter(e["date_evenement"], "mortalite", "employe", "post",
                "/api/v1/effectifs/evenements-mortalite-perte/", corps, "Mortalites_Pertes", n)

    periodes = defaultdict(list)
    for n, d in numerotees["Distributions_Provende"]:
        periodes[(d["reference_bassin"], d["reference_provende"], d["date_debut"], d["date_fin"])].append((n, d))
    for (bassin, provende, d0, d1), lignes in periodes.items():
        ajouter(_a(d1 + timedelta(days=1), time(0, 5)), "provende_periode", "employe", "post",
                "/api/v1/provende/consommations-provende/periode/", {
                    "id_bassin": Ref("bassin", bassin), "id_provende": Ref("provende", provende),
                    "date_debut": _iso(d0), "date_fin": _iso(d1),
                    "lignes": [{"id_hapa": Ref("hapa", x["reference_hapa"]) if x["reference_hapa"] else None,
                                "quantite_g": x["quantite_g"]} for _, x in lignes],
                }, "Distributions_Provende", lignes[0][0])

    for n, m in numerotees["Parametres_Environnementaux"]:
        ajouter(m["date_heure_prelevement"], "eau", "employe", "post", "/api/v1/environnement/", {
            "bassin": Ref("bassin", m["reference_bassin"]),
            "date_heure_prelevement": _iso(m["date_heure_prelevement"]),
            **{c: str(m[c]) for c in ("temperature_eau", "temperature_air", "oxygene", "ph",
                                     "nitrite", "nitrate", "ammoniac") if m[c] is not None},
        }, "Parametres_Environnementaux", n)

    del gro_par_ref, especes_lot
    return sorted(saisies, key=lambda s: (s.instant, s.rang))


# --- Exécution -----------------------------------------------------------------------

class _Client:
    """Appelle les vues de l'API en interne, authentifié comme l'utilisateur du rôle."""

    def __init__(self, utilisateurs):
        from django.conf import settings
        from rest_framework.test import APIRequestFactory

        hote = next((h for h in settings.ALLOWED_HOSTS if h and "*" not in h and not h.startswith(".")),
                    "localhost")
        self.factory = APIRequestFactory(SERVER_NAME=hote)
        self.utilisateurs = utilisateurs

    def appeler(self, role, methode, chemin, corps):
        from django.urls import resolve
        from rest_framework.test import force_authenticate

        requete = getattr(self.factory, methode)(chemin, corps, format="json")
        force_authenticate(requete, user=self.utilisateurs[role])
        correspondance = resolve(chemin)
        return correspondance.func(requete, *correspondance.args, **correspondance.kwargs)


def _comptes(mot_de_passe):
    from django.contrib.auth import get_user_model
    from apps.core.models import Role

    Utilisateur = get_user_model()
    utilisateurs = {}
    for role, (identifiant, libelle) in COMPTES.items():
        utilisateur = Utilisateur.objects.filter(username=identifiant).first()
        if utilisateur is None:
            utilisateur = Utilisateur.objects.create_user(
                identifiant, password=mot_de_passe, role=Role.objects.get(libelle=libelle), statut="ACTIF")
        utilisateurs[role] = utilisateur
    return utilisateurs


def _referentiels():
    from apps.effectifs.models import CategoriePerte, CauseMortalite
    from apps.provende.models import TypeProvende

    ids = {("type_provende", t.type): t.pk for t in TypeProvende.objects.all()}
    ids.update({("cause", c.libelle): c.pk for c in CauseMortalite.objects.all()})
    ids.update({("categorie_perte", c.libelle): c.pk for c in CategoriePerte.objects.all()})
    return ids


def _resoudre(valeur, ids, saisie):
    if isinstance(valeur, Ref):
        try:
            return ids[(valeur.type, valeur.reference)]
        except KeyError:
            raise ErreurImport(f"{saisie.feuille} ligne {saisie.ligne} : {valeur.type} « {valeur.reference} » "
                               "introuvable (pas encore créé ?).") from None
    if isinstance(valeur, dict):
        return {k: _resoudre(v, ids, saisie) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [_resoudre(v, ids, saisie) for v in valeur]
    return valeur


def importer(chemin_xlsx, *, mot_de_passe, afficher=None, essai=False):
    """Importe le fichier dans la base courante (vide) ; renvoie un récapitulatif.

    `essai=True` : répétition générale, toutes les saisies sont jouées puis annulées.
    """
    from django.db import transaction
    from apps.bassins.models import Bassin

    if Bassin.objects.exists():
        raise ErreurImport("La base contient déjà des bassins : l'import se fait uniquement sur une base vide.")
    if not mot_de_passe:
        raise ErreurImport("Mot de passe des comptes de démonstration absent (variable DEMO_MOT_DE_PASSE).")
    tables = lire(chemin_xlsx)
    ecarts = controler(tables)
    if ecarts:
        raise ErreurImport("Fichier incohérent, rien n'est importé :\n" + "\n".join(
            f"  {e.feuille} ligne {e.ligne} — {e.message}" for e in ecarts[:30]))
    saisies = planifier(tables)
    compteur = Counter()
    with transaction.atomic():
        client = _Client(_comptes(mot_de_passe))
        ids = _referentiels()
        for rang, saisie in enumerate(saisies, start=1):
            chemin = JETON.sub(lambda m: str(_resoudre(Ref(m.group(1), m.group(2)), ids, saisie)), saisie.chemin)
            corps = _resoudre(saisie.corps, ids, saisie)
            with horloge(saisie.instant):
                reponse = client.appeler(saisie.role, saisie.methode, chemin, corps)
            if reponse.status_code not in (200, 201):
                raise ErreurImport(
                    f"{saisie.feuille} ligne {saisie.ligne} ({saisie.instant:%Y-%m-%d %H:%M}) : "
                    f"{saisie.methode.upper()} {chemin} refusé ({reponse.status_code}) : "
                    f"{getattr(reponse, 'data', '')}")
            if saisie.cle:
                ids[saisie.cle] = reponse.data["id"]
            compteur[saisie.feuille] += 1
            if afficher and rang % 500 == 0:
                afficher(f"  {rang} / {len(saisies)} saisies ({saisie.instant:%Y-%m-%d})")
        if essai:
            transaction.set_rollback(True)
    return {"saisies": len(saisies), "par_feuille": dict(compteur), "essai": essai}


def main():
    arguments = [a for a in sys.argv[1:] if a != "--essai"]
    essai = "--essai" in sys.argv[1:]
    if len(arguments) != 1:
        print(__doc__)
        return 2
    try:
        recapitulatif = importer(arguments[0], mot_de_passe=os.environ.get("DEMO_MOT_DE_PASSE"),
                                 afficher=print, essai=essai)
    except ErreurImport as erreur:
        print(f"ÉCHEC de l'import : {erreur}")
        return 1
    if essai:
        print(f"ESSAI réussi : {recapitulatif['saisies']} saisies acceptées puis annulées, la base est restée vide.")
    else:
        print(f"Import terminé : {recapitulatif['saisies']} saisies.")
    for feuille, nombre in recapitulatif["par_feuille"].items():
        print(f"  {feuille} : {nombre}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
