"""Rôles métier : seule source des libellés de rôle (voir CONCEPTION_MATRICE_PERMISSIONS)."""

# Développeur, compte de support : accès à tout.
ADMINISTRATEUR = "Administrateur"
# Directeur des opérations : décisions de production, corrections, référentiels.
DIRECTEUR = "Directeur"
# Gérante : comptes utilisateurs ; consultation de la production.
GESTIONNAIRE = "Gestionnaire"
# Personnel de terrain : saisies des faits observés.
EMPLOYE = "Employé"

# Compte technique du service IA (FastAPI), jamais attribué à une personne :
# lecture du seul contexte d'élevage agrégé (route `contexte-ia`).
SERVICE_IA = "Service IA"

# Rôles des personnes (attribuables par l'API et le frontend).
ROLES_HUMAINS = (ADMINISTRATEUR, DIRECTEUR, GESTIONNAIRE, EMPLOYE)
ROLES = (*ROLES_HUMAINS, SERVICE_IA)

# TOUS = toutes les personnes. SERVICE_IA n'en fait volontairement pas partie :
# il n'hérite d'aucune lecture (LECTURE = {"list": TOUS, "retrieve": TOUS}).
TOUS = frozenset(ROLES_HUMAINS)
PILOTAGE = frozenset({ADMINISTRATEUR, DIRECTEUR})
TERRAIN = frozenset({ADMINISTRATEUR, DIRECTEUR, EMPLOYE})
COMPTES = frozenset({ADMINISTRATEUR, GESTIONNAIRE})
