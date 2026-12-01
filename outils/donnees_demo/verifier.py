"""Vérification « prêt à filmer » et fiche de tournage.

1. Vérifie l'état de la base le 01/12 : chaque lot est à la bonne étape (A sans lot,
   B clôturable, C en stock avec un étang libre, D actif à J195 avec ses alertes,
   H1 et H2 clôturés et évacués).
2. Calcule, à partir de la VRAIE base (registre des effectifs), les valeurs à taper
   dans le frontend pour chaque saisie de la vidéo.
3. Répétition générale : joue toute la séquence filmée avec ces valeurs exactes, dans
   l'ordre de la vidéo et à la vraie date, puis ANNULE tout (rien n'est écrit).
4. Écrit `sortie/fiche_tournage.md`.

    python outils/donnees_demo/verifier.py

Code de sortie 1 si un contrôle ou une étape de la répétition échoue.
"""
import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()

from django.utils import timezone

from outils.donnees_demo.scenario_config import FIN_DONNEES, LOTS

FICHE = Path(__file__).parent / "sortie" / "fiche_tournage.md"
JOUR_DE_TOURNAGE = FIN_DONNEES.date()
PERTE_B = {"hapa": "HAP-TRT-01", "quantite": 30, "categorie": "Écart d'inventaire",
           "justification": "Écart constaté au comptage de fin de traitement"}
OBSERVATION_TRAITEMENT_A = "Masculinisation à la 17α-méthyltestostérone (60 mg/kg d'aliment), en hapa"
OBSERVATION_CLOTURE_D = "Poids de vente atteint : fin de cycle, poissons destinés à la vente."
CODE_GROSSISSEMENT_C = "GR-2026-T03"
PART_HAPA_VENTE_B = 0.18
POURCENTAGE = 100  # retour de répétition : pesées initiale et finale sur tout le lot


@dataclass
class Appel:
    methode: str
    chemin: object                      # str ou callable(crees) -> str
    corps: object = None                # dict ou callable(crees) -> dict
    controle: Optional[Callable] = None  # callable(donnees) -> message d'échec ou None
    cle: Optional[str] = None           # nom sous lequel garder l'id créé


@dataclass
class Etape:
    numero: str
    titre: str
    compte: str
    champs: list
    voir: list
    appels: list = field(default_factory=list)
    resultat: str = "non jouée"


def _donnees(reponse):
    donnees = getattr(reponse, "data", None)
    return donnees.get("results", donnees) if isinstance(donnees, dict) and "results" in donnees else donnees


class _Verification:
    def __init__(self):
        from apps.bassins.models import Bassin, Hapa
        from apps.effectifs.models import CategoriePerte
        from apps.grossissement.models import LotGrossissement
        from apps.lots.models import Lot
        from apps.provende.models import Provende
        from apps.traitement.models import Traitement
        from django.contrib.auth import get_user_model
        from outils.donnees_demo.importer import COMPTES, _Client

        Utilisateur = get_user_model()
        self.client = _Client({role: Utilisateur.objects.get(username=identifiant)
                               for role, (identifiant, _) in COMPTES.items()})
        self.comptes = {role: identifiant for role, (identifiant, _) in COMPTES.items()}
        self.aujourdhui = timezone.localdate()
        self.bassin = {b.reference: b for b in Bassin.objects.all()}
        self.hapa = {h.reference: h for h in Hapa.objects.all()}
        self.lot = {l.reference: l for l in Lot.objects.all()}
        self.gro = {g.code: g for g in LotGrossissement.objects.all()}
        self.traitement = {t.lot.reference: t for t in Traitement.objects.select_related("lot")}
        self.provende = {p.reference: p for p in Provende.objects.all()}
        self.categorie = {c.libelle: c for c in CategoriePerte.objects.all()}
        self.lignes = []

    def appel(self, role, methode, chemin, corps=None):
        return self.client.appeler(role, methode, chemin, corps)

    def noter(self, ok, message):
        self.lignes.append(f"{'OK' if ok else 'ÉCHEC'} {message}")
        return ok

    # --- 1. État de la base ------------------------------------------------------

    def etat(self):
        from apps.ecloserie.models import Eclosion
        from apps.effectifs.calculs import effectifs_par_hapa

        a, b, c, d = (LOTS[k] for k in "ABCD")
        trt = self.bassin["BAS-TRT-01"]
        effectifs_trt = effectifs_par_hapa(trt.pk, a_la_date=self.aujourdhui)
        self.noter(Eclosion.objects.filter(reference="ECL-2026-T05").exists()
                   and a.reference_lot not in self.lot, "A : éclosion ECL-2026-T05 présente, lot à créer")
        self.noter(all(effectifs_trt.get((self.hapa[h].pk, "TILAPIA"), 0) == 0 for h in a.hapas_traitement),
                   "A : HAP-TRT-03 et HAP-TRT-04 vides")
        apercu = _donnees(self.appel("employe", "get",
                                     f"/api/v1/traitement/{self.traitement[b.reference_lot].pk}/apercu-cloture/"))
        self.noter(bool(apercu and apercu.get("cloturable")) and not apercu.get("cloture_anticipee"),
                   f"B : traitement clôturable dans les temps ({apercu and apercu.get('raison_refus') or 'J25'})")
        self.noter(self.lot[c.reference_lot].stade == "EN_STOCK", "C : lot en stock")
        h2 = self.gro[LOTS["H2"].reference_gro]
        self.noter(h2.evacue_le is not None and not any(
            g.bassin_id == self.bassin["BAS-GRO-02"].pk and g.statut == "ACTIF" for g in self.gro.values()),
            "C : étang BAS-GRO-02 libre (H2 évacué)")
        lot_d = self.gro[d.reference_gro]
        suivi = _donnees(self.appel("employe", "get", f"/api/v1/grossissement/lots-grossissement/{lot_d.pk}/suivi/"))
        codes = {alerte["code"] for alerte in suivi["alertes"]}
        prochaine = suivi["calendrier"]["prochaine_pesee"] or {}
        self.noter(suivi["lot"]["statut"] == "ACTIF" and suivi["lot"]["jour_de_cycle"] == 195,
                   f"D : actif à J{suivi['lot']['jour_de_cycle']} (attendu J195)")
        self.noter(prochaine.get("date_prevue") == self.aujourdhui.isoformat() and not prochaine.get("en_retard"),
                   f"D : prochaine pesée le {prochaine.get('date_prevue')}, sans retard")
        self.noter({"OXYGENE_BAS", "MORTALITE_ELEVEE"} <= codes and "POIDS_VENTE_ATTEINT" not in codes,
                   f"D : alertes {sorted(codes)}")
        historique = _donnees(self.appel("employe", "get", "/api/v1/grossissement/lots-grossissement/historique-clotures/"))
        clotures = {h["code"]: h for h in historique}
        for cle in ("H1", "H2"):
            ligne = clotures.get(LOTS[cle].reference_gro)
            self.noter(bool(ligne and ligne.get("evacue")), f"{cle} : clôturé et évacué ({LOTS[cle].reference_gro})")
        self.suivi_d = suivi

    # --- 2. Valeurs à taper ----------------------------------------------------------

    def etapes(self):
        from apps.effectifs.calculs import effectif_vivant, effectifs_par_hapa
        from outils.donnees_demo.simulation.scenario import construire_scenario

        attendus = construire_scenario().attendus
        a, b, c, d = (LOTS[k] for k in "ABCD")
        trt, stk = self.bassin["BAS-TRT-01"], self.bassin["BAS-STK-01"]
        jour = self.aujourdhui.isoformat()
        effectifs_trt = effectifs_par_hapa(trt.pk, a_la_date=self.aujourdhui)
        finaux_b = {h: effectifs_trt.get((self.hapa[h].pk, "TILAPIA"), 0) for h in b.hapas_traitement}
        finaux_b[PERTE_B["hapa"]] -= PERTE_B["quantite"]
        total_b = sum(finaux_b.values())
        vente_b = round(total_b * PART_HAPA_VENTE_B)
        gro_b = [(total_b - vente_b) // 2 + (total_b - vente_b) % 2, (total_b - vente_b) // 2]
        stock_b = [("HAP-STK-03", gro_b[0], "GROSSISSEMENT"), ("HAP-STK-04", gro_b[1], "GROSSISSEMENT"),
                   ("HAP-STK-05", vente_b, "VENTE")]
        effectifs_stk = effectifs_par_hapa(stk.pk, a_la_date=self.aujourdhui)
        effectif_c = sum(effectifs_stk.get((self.hapa[h].pk, "TILAPIA"), 0) for h in c.hapas_stock)
        n_c = math.ceil(effectif_c * POURCENTAGE / 100)
        poids_c = attendus["C"]["poids_30_11"]
        lot_d = self.gro[d.reference_gro]
        vivants_d = effectif_vivant(lot_d.bassin_id, "TILAPIA", a_la_date=self.aujourdhui)
        n_d = math.ceil(vivants_d * POURCENTAGE / 100)
        poids_d = attendus["D"]["poids_30_11"]
        provende_trt = "PRV-26T4-TRT"
        mesure = (self.suivi_d.get("parametres_environnementaux") or {})
        self.valeurs = {"finaux_b": finaux_b, "effectif_c": effectif_c, "vivants_d": vivants_d}

        def verifie(cle, attendu):
            return lambda donnees: None if donnees.get(cle) == attendu else f"{cle} = {donnees.get(cle)} (attendu {attendu})"

        return [
            Etape("1", "A — Créer le lot depuis l'éclosion", self.comptes["directeur"], [
                ("Référence", a.reference_lot), ("Éclosion", "ECL-2026-T05 (7 000 alevins)"),
                ("Date de création", f"{jour} (aujourd'hui)"), ("Parcours de production", "Traitement requis")],
                ["Lot créé au stade « Créé », espèce Tilapia, 7 000 alevins."],
                [Appel("post", "/api/v1/lots/", {
                    "reference": a.reference_lot, "id_eclosion": self._eclosion("ECL-2026-T05"),
                    "date_creation": timezone.now().isoformat(), "parcours_production": "TRAITEMENT_REQUIS"},
                    cle="lot_a")]),
            Etape("2", "A — Ouvrir le traitement hormonal", self.comptes["directeur"], [
                ("Lot", a.reference_lot), ("Bassin", "BAS-TRT-01"), ("Provende", provende_trt),
                ("Date d'ouverture", jour), ("Hapa HAP-TRT-03", "3 500"), ("Hapa HAP-TRT-04", "3 500"),
                ("Effectif initial", "7 000"), ("Observation", OBSERVATION_TRAITEMENT_A)],
                ["Traitement « En cours », J1, fin prévue le 2026-12-26 (25 jours)."],
                [Appel("post", "/api/v1/traitement/", lambda crees: {
                    "id_lot": crees["lot_a"], "id_bassin": trt.pk, "id_used_provende": self.provende[provende_trt].pk,
                    "date_ouverture": jour, "effectif_initial": 7000, "observation": OBSERVATION_TRAITEMENT_A,
                    "hapas": [{"id_hapa": self.hapa["HAP-TRT-03"].pk, "effectif_initial": 3500},
                              {"id_hapa": self.hapa["HAP-TRT-04"].pk, "effectif_initial": 3500}]})]),
            Etape("3", "B — Montrer les paramètres d'eau et les mortalités du traitement", self.comptes["employe"], [
                ("Bassin", "BAS-TRT-01"), ("Lot", b.reference_lot)],
                ["Mesures d'eau deux fois par jour depuis le 2026-11-06 (bassin bétonné, ≈ 27–29 °C).",
                 "Mortalités datées des deux hapas (surtout les premiers jours) et la perte du 2026-11-19 "
                 "(HAP-TRT-02, fuite, 35 poissons)."], []),
            Etape("4", "B — Déclarer la perte de fin de cycle", self.comptes["employe"], [
                ("Type", "Perte"), ("Bassin", "BAS-TRT-01"), ("Hapa", PERTE_B["hapa"]), ("Espèce", "Tilapia"),
                ("Date et heure", "maintenant (valeur proposée)"), ("Quantité", str(PERTE_B["quantite"])),
                ("Catégorie de perte", PERTE_B["categorie"]), ("Justification", PERTE_B["justification"])],
                [f"Perte enregistrée, rattachée au lot {b.reference_lot}."],
                [Appel("post", "/api/v1/effectifs/evenements-mortalite-perte/", {
                    "type_evenement": "PERTE", "id_bassin": trt.pk, "id_hapa": self.hapa[PERTE_B["hapa"]].pk,
                    "espece": "TILAPIA", "quantite": PERTE_B["quantite"], "date_evenement": timezone.now().isoformat(),
                    "id_categorie": self.categorie[PERTE_B["categorie"]].pk,
                    "justification": PERTE_B["justification"]})]),
            Etape("5", "B — Aperçu puis clôture du traitement (25 jours)", self.comptes["directeur"], [
                ("Lot", b.reference_lot), ("Date de clôture", f"{jour} (aujourd'hui)")],
                [f"Aperçu : J25, « dans les temps », effectif final {total_b} "
                 f"({', '.join(f'{h} = {n}' for h, n in finaux_b.items())}).",
                 "Après clôture : message de succès et proposition de mise en stock."],
                [Appel("get", f"/api/v1/traitement/{self.traitement[b.reference_lot].pk}/apercu-cloture/",
                       controle=verifie("effectif_final", total_b)),
                 Appel("post", f"/api/v1/traitement/{self.traitement[b.reference_lot].pk}/cloturer/", {})]),
            Etape("6", "B — Mise en stock vers grossissement ET vente", self.comptes["directeur"], [
                ("Lot", b.reference_lot), ("Bassin", "BAS-STK-01"),
                *[(f"Hapa {h}", f"{n} — {'Grossissement' if dest == 'GROSSISSEMENT' else 'Vente'}")
                  for h, n, dest in stock_b],
                ("Total", f"{total_b} (= effectif final, aucun écart)"),
                ("Date et heure", "maintenant (valeur proposée)")],
                ["Mise en stock « Mixte » (hapas grossissement et vente) ; le blocage des hapas de traitement est levé."],
                [Appel("post", "/api/v1/stocks/", {
                    "id_lot": self.lot[b.reference_lot].pk, "id_bassin": stk.pk,
                    "hapas": [{"id_hapa": self.hapa[h].pk, "effectif_entrant": n, "destination": dest}
                              for h, n, dest in stock_b]})]),
            Etape("7", "C — Sortie vers le grossissement avec pesée initiale", self.comptes["directeur"], [
                ("Lot d'origine", c.reference_lot), ("Bassin de destination", "BAS-GRO-02"),
                ("Code du lot de grossissement", CODE_GROSSISSEMENT_C), ("Date de mise en place", jour),
                ("Effectif entrant", str(effectif_c)), ("Date de la pesée initiale", jour),
                ("Pourcentage d'échantillon", f"{POURCENTAGE} %"), ("Poissons pesés", str(n_c)),
                ("Poids total pesé (g)", f"{n_c * poids_c:.2f}")],
                [f"Aperçu : quantité sortie {effectif_c}, échantillon conforme, poids moyen {poids_c:.2f} g.",
                 f"Lot {CODE_GROSSISSEMENT_C} actif à J0 ; le lot {c.reference_lot} passe « En grossissement »."],
                [Appel("post", "/api/v1/grossissement/lots-grossissement/apercu-sortie/", self._corps_sortie(
                    c, effectif_c, n_c, poids_c), controle=verifie("echantillon_conforme", True)),
                 Appel("post", "/api/v1/grossissement/lots-grossissement/",
                       self._corps_sortie(c, effectif_c, n_c, poids_c))]),
            Etape("8", "D — Tableau de bord du suivi et explication IA", self.comptes["directeur"], [
                ("Lot", d.reference_gro), ("Alerte à faire expliquer", "OXYGENE_BAS (puis MORTALITE_ELEVEE)")],
                [f"J195, {vivants_d} poissons vivants, dernière pesée J180 sous 250 g, prochaine pesée aujourd'hui.",
                 f"Alertes : {', '.join(a['code'] for a in self.suivi_d['alertes'])}.",
                 (f"Dernière mesure d'eau ({str(mesure.get('date_heure_prelevement'))[:16].replace('T', ' ')}) : "
                  f"eau {mesure.get('temperature_eau')} °C, oxygène {mesure.get('oxygene')} mg/L, "
                  f"pH {mesure.get('ph')}.") if mesure else "Dernière mesure d'eau : aube du 01/12.",
                 "Le service IA (fish-farm-ai) doit tourner pour le bouton « Expliquer »."], []),
            Etape("9", "D — Pesée finale (J195)", self.comptes["employe"], [
                ("Lot", d.reference_gro), ("Date", jour), ("Pourcentage d'échantillon", f"{POURCENTAGE} %"),
                ("Poissons pesés", str(n_d)), ("Poids total pesé (g)", f"{n_d * poids_d:.2f}")],
                [f"Poids moyen {poids_d:.2f} g ≥ 250 g : alerte « Poids de vente atteint »."],
                [Appel("post", "/api/v1/grossissement/pesees/", {
                    "id_lot_grossissement": lot_d.pk, "date": jour, "nombre_poissons_peses": n_d,
                    "poids_total_g": f"{n_d * poids_d:.2f}", "pourcentage_echantillon": str(POURCENTAGE)})]),
            Etape("10", "D — Aperçu puis clôture du lot", self.comptes["directeur"], [
                ("Lot", d.reference_gro), ("Observation", OBSERVATION_CLOTURE_D)],
                [f"Aperçu : clôturable, poids final {poids_d:.2f} g, effectif final {vivants_d}.",
                 f"Lot clôturé ; le lot d'origine {d.reference_lot} passe « Clôturé »."],
                [Appel("get", f"/api/v1/grossissement/lots-grossissement/{lot_d.pk}/apercu-cloture/",
                       controle=verifie("cloturable", True)),
                 Appel("post", f"/api/v1/grossissement/lots-grossissement/{lot_d.pk}/cloturer/",
                       {"observation": OBSERVATION_CLOTURE_D})]),
            Etape("11", "D — Évacuer le bassin (libérer BAS-GRO-01)", self.comptes["directeur"], [
                ("Lot", d.reference_gro)],
                [f"Sortie de {vivants_d} poissons datée de la clôture ; BAS-GRO-01 libre ; "
                 "le lot apparaît évacué dans l'historique des clôtures."],
                [Appel("post", f"/api/v1/grossissement/lots-grossissement/{lot_d.pk}/evacuer/", {})]),
        ]

    def _eclosion(self, reference):
        from apps.ecloserie.models import Eclosion
        return Eclosion.objects.get(reference=reference).pk

    def _corps_sortie(self, c, effectif, nombre, poids):
        jour = self.aujourdhui.isoformat()
        return {"id_lot": self.lot[c.reference_lot].pk, "id_bassin_destination": self.bassin["BAS-GRO-02"].pk,
                "date_pesee_initiale": jour, "pourcentage_echantillon": str(POURCENTAGE),
                "nombre_poissons_peses": nombre, "poids_total_g": f"{nombre * poids:.2f}",
                "date_mise_en_place": jour, "effectif_entrant": effectif, "code": CODE_GROSSISSEMENT_C}

    # --- 3. Répétition générale --------------------------------------------------------

    def repetition(self, etapes):
        from django.db import transaction

        roles = {identifiant: role for role, identifiant in self.comptes.items()}
        crees = {}
        with transaction.atomic():
            echec = False
            for etape in etapes:
                if echec:
                    break
                etape.resultat = "OK (rien à saisir)" if not etape.appels else "OK"
                for appel in etape.appels:
                    chemin = appel.chemin(crees) if callable(appel.chemin) else appel.chemin
                    corps = appel.corps(crees) if callable(appel.corps) else appel.corps
                    reponse = self.appel(roles[etape.compte], appel.methode, chemin, corps)
                    donnees = getattr(reponse, "data", None)
                    probleme = None
                    if reponse.status_code not in (200, 201):
                        probleme = f"{appel.methode.upper()} {chemin} → {reponse.status_code} : {donnees}"
                    elif appel.controle:
                        probleme = appel.controle(donnees)
                    if probleme:
                        etape.resultat, echec = f"ÉCHEC — {probleme}", True
                        break
                    if appel.cle:
                        crees[appel.cle] = donnees["id"]
                self.noter(not etape.resultat.startswith("ÉCHEC"), f"répétition {etape.numero} : {etape.titre}")
            transaction.set_rollback(True)

    # --- 4. Fiche ------------------------------------------------------------------------

    def ecrire_fiche(self, etapes, chemin=FICHE):
        l = ["# Fiche de tournage — démonstration du 01/12/2026", "",
             f"Générée le {timezone.localtime():%Y-%m-%d %H:%M} à partir de la base de démonstration. "
             "Chaque saisie ci-dessous a été jouée à blanc (répétition générale annulée) : "
             "les valeurs passent toutes les règles de l'application.", "",
             "## Avant de filmer", "",
             "- Backend sur la base `fishfarm_demo` (`DB_NAME=fishfarm_demo` dans `.env`), frontend sur http://localhost:3000.",
             "- Service IA (fish-farm-ai) démarré, pour l'explication d'alerte (étape 8).",
             f"- Comptes : Directeur `{self.comptes['directeur']}`, Employé `{self.comptes['employe']}` "
             "(mot de passe : `DEMO_MOT_DE_PASSE` dans `.env`).",
             "- Filmer le 01/12/2026 : les échéances (J25 de B, J195 de D) tombent ce jour-là.", "",
             "## Contrôles « prêt à filmer »", ""]
        l += [f"- {ligne}" for ligne in self.lignes]
        for etape in etapes:
            l += ["", f"## {etape.numero}. {etape.titre}", "", f"Compte : `{etape.compte}` · répétition : {etape.resultat}", "",
                  "| Champ | Valeur à saisir |", "|---|---|"]
            l += [f"| {champ} | {valeur} |" for champ, valeur in etape.champs]
            l += ["", "Ce que tu dois voir :"] + [f"- {texte}" for texte in etape.voir]
        l += ["", "## Refaire une prise", "",
              "Restaurer la base « prêt à filmer » (≈ 10 s), puis redémarrer le backend :", "",
              "```", "docker exec -i fish_farm_db pg_restore -U fish_farm -d fishfarm_demo --clean --if-exists "
              "< ../fishfarm_demo_pret.dump", "docker restart fish_farm_backend", "```", ""]
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text("\n".join(l), encoding="utf-8")


def verifier(fiche=FICHE):
    """Lignes OK / ÉCHEC ; écrit la fiche de tournage si la date est la bonne."""
    aujourdhui = timezone.localdate()
    if aujourdhui != JOUR_DE_TOURNAGE:
        return [f"ÉCHEC date : nous sommes le {aujourdhui}, les données sont prêtes pour le {JOUR_DE_TOURNAGE}. "
                "Décaler les dates dans scenario_config.py, régénérer et réimporter."]
    verification = _Verification()
    verification.etat()
    etapes = verification.etapes()
    verification.repetition(etapes)
    verification.ecrire_fiche(etapes, fiche)
    return verification.lignes


def main():
    lignes = verifier()
    for ligne in lignes:
        print(ligne)
    if not any(ligne.startswith("ÉCHEC") for ligne in lignes):
        print(f"Fiche de tournage : {FICHE}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
