"""Accès à Oracle. Les valeurs passent toujours par des variables liées."""
import os
from contextlib import contextmanager

import oracledb

oracledb.defaults.fetch_decimals = True   # montants exacts, pas de float


@contextmanager
def transaction():
    """COMMIT si tout se passe bien, ROLLBACK à la moindre erreur."""
    connexion = oracledb.connect(
        user=os.environ["ORACLE_USER"],
        password=os.environ["ORACLE_PASSWORD"],
        dsn=os.environ["ORACLE_DSN"],
    )
    try:
        with connexion.cursor() as curseur:
            yield curseur
        connexion.commit()
    except Exception:
        connexion.rollback()
        raise
    finally:
        connexion.close()


def lire(curseur, sql, **valeurs):
    curseur.execute(sql, valeurs)
    colonnes = [c[0].lower() for c in curseur.description]
    return [dict(zip(colonnes, ligne)) for ligne in curseur.fetchall()]


def categories(curseur):
    return lire(curseur, "SELECT id_categorie, nom, plafond FROM categorie ORDER BY id_categorie")


def totaux_du_mois(curseur, mois):
    return lire(curseur, """
        SELECT c.nom, c.plafond, NVL(v.total, 0) AS total
          FROM categorie c
          LEFT JOIN v_total_mois v
            ON v.id_categorie = c.id_categorie AND v.mois = :mois
         ORDER BY total DESC, c.nom""", mois=mois)


def depenses_du_mois(curseur, mois):
    return lire(curseur, """
        SELECT d.id_depense, d.date_depense, d.libelle, d.montant, c.nom AS categorie
          FROM depense d
          JOIN categorie c ON c.id_categorie = d.id_categorie
         WHERE d.date_depense >= :mois
           AND d.date_depense <  ADD_MONTHS(:mois, 1)
         ORDER BY d.date_depense DESC, d.id_depense DESC""", mois=mois)


def alertes_du_mois(curseur, mois):
    return lire(curseur, """
        SELECT c.nom, a.total, a.plafond
          FROM alerte a
          JOIN categorie c ON c.id_categorie = a.id_categorie
         WHERE a.mois = :mois
         ORDER BY c.nom""", mois=mois)


def enregistrer(curseur, phrase, lignes):
    """La phrase et ses dépenses, dans la même transaction."""
    id_saisie = None
    if phrase:
        sortie = curseur.var(int)
        curseur.execute(
            "INSERT INTO saisie (texte) VALUES (:texte) RETURNING id_saisie INTO :id",
            {"texte": phrase, "id": sortie})
        id_saisie = sortie.getvalue()[0]
    for ligne in lignes:
        curseur.execute("""
            INSERT INTO depense (id_saisie, id_categorie, libelle, montant, date_depense)
            VALUES (:id_saisie, :id_categorie, :libelle, :montant, :jour)""", {
                "id_saisie": id_saisie,
                "id_categorie": ligne["id_categorie"],
                "libelle": ligne["libelle"],
                "montant": ligne["montant"],
                "jour": ligne["date"],
            })


def supprimer(curseur, id_depense):
    curseur.execute("DELETE FROM depense WHERE id_depense = :id", {"id": id_depense})


def fixer_plafond(curseur, id_categorie, plafond):
    curseur.callproc("fixer_plafond", [id_categorie, plafond])
