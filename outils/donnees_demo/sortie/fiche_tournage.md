# Fiche de tournage — démonstration du 01/12/2026

Générée le 2026-12-01 06:19 à partir de la base de démonstration. Chaque saisie ci-dessous a été jouée à blanc (répétition générale annulée) : les valeurs passent toutes les règles de l'application.

## Avant de filmer

- Backend sur la base `fishfarm_demo` (`DB_NAME=fishfarm_demo` dans `.env`), frontend sur http://localhost:3000.
- Service IA (fish-farm-ai) démarré, pour l'explication d'alerte (étape 8).
- Comptes : Directeur `directeur_fish-farm`, Employé `employe_fish-farm` (mot de passe commun défini par `DEMO_MOT_DE_PASSE` dans `.env`).
- Filmer le 01/12/2026 : les échéances (J25 de B, J195 de D) tombent ce jour-là.

## Contrôles « prêt à filmer »

- OK A : éclosion ECL-2026-T05 présente, lot à créer
- OK A : HAP-TRT-03 et HAP-TRT-04 vides
- OK B : traitement clôturable dans les temps (J25)
- OK C : lot en stock
- OK C : étang BAS-GRO-02 libre (H2 évacué)
- OK D : actif à J195 (attendu J195)
- OK D : prochaine pesée le 2026-12-01, sans retard
- OK D : alertes ['MORTALITE_ELEVEE', 'OXYGENE_BAS']
- OK H1 : clôturé et évacué (GR-2026-C01)
- OK H2 : clôturé et évacué (GR-2026-T01)
- OK répétition 1 : A — Créer le lot depuis l'éclosion
- OK répétition 2 : A — Ouvrir le traitement hormonal
- OK répétition 3 : B — Montrer les paramètres d'eau et les mortalités du traitement
- OK répétition 4 : B — Déclarer la perte de fin de cycle
- OK répétition 5 : B — Aperçu puis clôture du traitement (25 jours)
- OK répétition 6 : B — Mise en stock vers grossissement ET vente
- OK répétition 7 : C — Sortie vers le grossissement avec pesée initiale
- OK répétition 8 : D — Tableau de bord du suivi et explication IA
- OK répétition 9 : D — Pesée finale (J195)
- OK répétition 10 : D — Aperçu puis clôture du lot
- OK répétition 11 : D — Évacuer le bassin (libérer BAS-GRO-01)

## 1. A — Créer le lot depuis l'éclosion

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Référence | LOT-2026-T05 |
| Éclosion | ECL-2026-T05 (7 000 alevins) |
| Date de création | 2026-12-01 (aujourd'hui) |
| Parcours de production | Traitement requis |

Ce que tu dois voir :
- Lot créé au stade « Créé », espèce Tilapia, 7 000 alevins.

## 2. A — Ouvrir le traitement hormonal

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | LOT-2026-T05 |
| Bassin | BAS-TRT-01 |
| Provende | PRV-26T4-TRT |
| Date d'ouverture | 2026-12-01 |
| Hapa HAP-TRT-03 | 3 500 |
| Hapa HAP-TRT-04 | 3 500 |
| Effectif initial | 7 000 |
| Observation | Masculinisation à la 17α-méthyltestostérone (60 mg/kg d'aliment), en hapa |

Ce que tu dois voir :
- Traitement « En cours », J1, fin prévue le 2026-12-26 (25 jours).

## 3. B — Montrer les paramètres d'eau et les mortalités du traitement

Compte : `employe_fish-farm` · répétition : OK (rien à saisir)

| Champ | Valeur à saisir |
|---|---|
| Bassin | BAS-TRT-01 |
| Lot | LOT-2026-T04 |

Ce que tu dois voir :
- Mesures d'eau deux fois par jour depuis le 2026-11-06 (bassin bétonné, ≈ 27–29 °C).
- Mortalités datées des deux hapas (surtout les premiers jours) et la perte du 2026-11-19 (HAP-TRT-02, fuite, 35 poissons).

## 4. B — Déclarer la perte de fin de cycle

Compte : `employe_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Type | Perte |
| Bassin | BAS-TRT-01 |
| Hapa | HAP-TRT-01 |
| Espèce | Tilapia |
| Date et heure | maintenant (valeur proposée) |
| Quantité | 30 |
| Catégorie de perte | Écart d'inventaire |
| Justification | Écart constaté au comptage de fin de traitement |

Ce que tu dois voir :
- Perte enregistrée, rattachée au lot LOT-2026-T04.

## 5. B — Aperçu puis clôture du traitement (25 jours)

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | LOT-2026-T04 |
| Date de clôture | 2026-12-01 (aujourd'hui) |

Ce que tu dois voir :
- Aperçu : J25, « dans les temps », effectif final 6620 (HAP-TRT-01 = 3363, HAP-TRT-02 = 3257).
- Après clôture : message de succès et proposition de mise en stock.

## 6. B — Mise en stock vers grossissement ET vente

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | LOT-2026-T04 |
| Bassin | BAS-STK-01 |
| Hapa HAP-STK-03 | 2714 — Grossissement |
| Hapa HAP-STK-04 | 2714 — Grossissement |
| Hapa HAP-STK-05 | 1192 — Vente |
| Total | 6620 (= effectif final, aucun écart) |
| Date et heure | maintenant (valeur proposée) |

Ce que tu dois voir :
- Mise en stock « Mixte » (hapas grossissement et vente) ; le blocage des hapas de traitement est levé.

## 7. C — Sortie vers le grossissement avec pesée initiale

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot d'origine | LOT-2026-T03 |
| Bassin de destination | BAS-GRO-02 |
| Code du lot de grossissement | GR-2026-T03 |
| Date de mise en place | 2026-12-01 |
| Effectif entrant | 6438 |
| Date de la pesée initiale | 2026-12-01 |
| Pourcentage d'échantillon | 100 % |
| Poissons pesés | 6438 |
| Poids total pesé (g) | 96570.00 |

Ce que tu dois voir :
- Aperçu : quantité sortie 6438, échantillon conforme, poids moyen 15.00 g.
- Lot GR-2026-T03 actif à J0 ; le lot LOT-2026-T03 passe « En grossissement ».

## 8. D — Tableau de bord du suivi et explication IA

Compte : `directeur_fish-farm` · répétition : OK (rien à saisir)

| Champ | Valeur à saisir |
|---|---|
| Lot | GR-2026-T02 |
| Alerte à faire expliquer | OXYGENE_BAS (puis MORTALITE_ELEVEE) |

Ce que tu dois voir :
- J195, 4797 poissons vivants, dernière pesée J180 sous 250 g, prochaine pesée aujourd'hui.
- Alertes : OXYGENE_BAS, MORTALITE_ELEVEE.
- Dernière mesure d'eau (2026-12-01 06:00) : eau 25.46 °C, oxygène 2.6 mg/L, pH 7.23.
- Le service IA (fish-farm-ai) doit tourner pour le bouton « Expliquer ».

## 9. D — Pesée finale (J195)

Compte : `employe_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | GR-2026-T02 |
| Date | 2026-12-01 |
| Pourcentage d'échantillon | 100 % |
| Poissons pesés | 4797 |
| Poids total pesé (g) | 1223235.00 |

Ce que tu dois voir :
- Poids moyen 255.00 g ≥ 250 g : alerte « Poids de vente atteint ».

## 10. D — Aperçu puis clôture du lot

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | GR-2026-T02 |
| Observation | Poids de vente atteint : fin de cycle, poissons destinés à la vente. |

Ce que tu dois voir :
- Aperçu : clôturable, poids final 255.00 g, effectif final 4797.
- Lot clôturé ; le lot d'origine LOT-2026-T02 passe « Clôturé ».

## 11. D — Évacuer le bassin (libérer BAS-GRO-01)

Compte : `directeur_fish-farm` · répétition : OK

| Champ | Valeur à saisir |
|---|---|
| Lot | GR-2026-T02 |

Ce que tu dois voir :
- Sortie de 4797 poissons datée de la clôture ; BAS-GRO-01 libre ; le lot apparaît évacué dans l'historique des clôtures.

## Refaire une prise

Restaurer la base « prêt à filmer » (≈ 10 s), puis redémarrer le backend :

```
docker exec -i fish_farm_db pg_restore -U fish_farm -d fishfarm_demo --clean --if-exists < ../fishfarm_demo_pret.dump
docker restart fish_farm_backend
```
