"""Contexte d'élevage d'un lot transmis au service IA (lecture seule).

Lit la base et passe des valeurs simples aux fonctions pures de
`agregats.py`. Les blocs communs avec la page de suivi (`lot`,
`dernieres_valeurs`, `alertes`, `seuil`, `calendrier.prochaine_pesee`)
viennent de `suivi.suivi_lot`, sans copie de code : même format.

Rien de brut ne sort : ni ligne de mesure, de distribution ou de mouvement,
ni texte libre (observation, justification, motif, remarques), ni identité
d'utilisateur. Seuls les champs nommés ci-dessous sont lus.
"""
from datetime import timedelta

from django.db.models import F, Sum
from django.utils import timezone

from apps.effectifs.calculs import effectifs_du_bassin
from apps.effectifs.models import EvenementMortalitePerte, MouvementEffectif
from apps.environnement.models import ParametreEnvironnemental
from apps.provende.calculs import jours_periode, repartir_par_jour
from apps.provende.services import saisies_touchant

from .agregats import (
    FENETRE_CONTEXTE_JOURS,
    agregat_alimentation,
    agregat_bassin,
    agregat_eau,
    agregat_mortalite_pertes,
    periode_contexte,
    tendance_croissance,
)
from .alertes_lot import debut_du_jour
from .calculs import MesureEau
from .suivi import suivi_lot


def _bornes(periode):
    """Instants [début du premier jour, début du lendemain du dernier jour[."""
    date_debut, date_fin = periode
    return debut_du_jour(date_debut), debut_du_jour(date_fin + timedelta(days=1))


def _mesures_eau(lot, periode):
    debut, fin = _bornes(periode)
    mesures = ParametreEnvironnemental.objects.filter(
        bassin_id=lot.bassin_id,
        date_heure_prelevement__gte=max(debut, lot.date_mise_en_place),
        date_heure_prelevement__lt=fin,
    ).order_by("date_heure_prelevement", "id")
    return [
        MesureEau(
            date_heure=timezone.localtime(mesure["date_heure_prelevement"]),
            oxygene=mesure["oxygene"],
            temperature_eau=mesure["temperature_eau"],
            ammoniac=mesure["ammoniac"],
            nitrite=mesure["nitrite"],
            nitrate=mesure["nitrate"],
            ph=mesure["ph"],
        )
        for mesure in mesures.values(
            "date_heure_prelevement", "oxygene", "temperature_eau",
            "ammoniac", "nitrite", "nitrate", "ph",
        )
    ]


def _distributions(lot, periode):
    """[(jour, type, kg, id de saisie)] : saisies du bassin réparties sur les jours de la fenêtre."""
    date_debut, date_fin = periode
    jours = []
    for saisie in saisies_touchant(lot.bassin_id, date_debut, date_fin).select_related("provende__type_provende"):
        debut, fin = jours_periode(saisie)
        for jour, kg in repartir_par_jour(debut, fin, saisie.quantite_kg).items():
            if date_debut <= jour <= date_fin:
                jours.append((jour, saisie.provende.type_provende.type, kg, saisie.pk))
    return jours


def _mortalite_pertes(lot, periode):
    """Registre (totaux) et événements valides liés (libellés), compartiment du lot."""
    date_debut, date_fin = periode
    mouvements = MouvementEffectif.objects.filter(
        bassin_id=lot.bassin_id,
        espece=lot.espece,
        date_evenement__gte=date_debut,
        date_evenement__lte=date_fin,
        annulations_associees__isnull=True,
    )

    def par_jour(type_mouvement):
        return {
            ligne["date_evenement"]: ligne["quantite"]
            for ligne in mouvements.filter(type_mouvement=type_mouvement)
            .values("date_evenement")
            .annotate(quantite=Sum("quantite"))
        }

    def libelles(type_mouvement, champ):
        return [
            (ligne["libelle"], ligne["quantite"])
            for ligne in EvenementMortalitePerte.objects.filter(
                statut=EvenementMortalitePerte.Statut.VALIDE,
                mouvement__in=mouvements.filter(type_mouvement=type_mouvement),
                **{f"{champ}__isnull": False},
            )
            .values(libelle=F(f"{champ}__libelle"))
            .annotate(quantite=Sum("mouvement__quantite"))
        ]

    morts = MouvementEffectif.TypeMouvement.MORTALITE
    pertes = MouvementEffectif.TypeMouvement.PERTE
    return agregat_mortalite_pertes(
        morts_par_jour=par_jour(morts),
        pertes_par_jour=par_jour(pertes),
        causes=libelles(morts, "cause_mortalite"),
        categories=libelles(pertes, "categorie_perte"),
        periode=periode,
    )


def contexte_ia_lot(lot, date_reference):
    """Contrat `contexte-ia` : blocs du suivi + agrégats de la fenêtre de 7 jours."""
    suivi = suivi_lot(lot, date_reference)
    # Lot clôturé : la fenêtre s'arrête à la clôture, comme le cycle du suivi.
    date_fin = (
        min(date_reference, lot.date_cloture) if lot.date_cloture is not None else date_reference
    )
    periode = periode_contexte(lot.date_entree, date_fin)
    bassin = agregat_bassin(
        reference=lot.bassin.reference,
        categorie=lot.bassin.categorie,
        capacite_poissons=lot.bassin.capacity,
        effectifs_par_espece=effectifs_du_bassin(lot.bassin_id, date_fin),
        autres_lots=suivi["autres_lots_du_bassin"],
    )
    return {
        "lot": suivi["lot"],
        "dernieres_valeurs": suivi["dernieres_valeurs"],
        "alertes": suivi["alertes"],
        "seuil": suivi["seuil"],
        "calendrier": {"prochaine_pesee": suivi["calendrier"]["prochaine_pesee"]},
        "contexte_elevage": {
            "fenetre_jours": FENETRE_CONTEXTE_JOURS,
            "date_debut": periode[0],
            "date_fin": periode[1],
            "bassin": bassin,
            "eau": agregat_eau(_mesures_eau(lot, periode), periode),
            "alimentation": agregat_alimentation(
                _distributions(lot, periode), periode, bassin_mixte=bassin["bassin_mixte"]
            ),
            "mortalite_pertes": _mortalite_pertes(lot, periode),
            "tendance_croissance": tendance_croissance(suivi["series"]),
        },
    }
