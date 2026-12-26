"""Karni : un carnet de dépenses qu'on remplit en écrivant une phrase."""
import logging
import os
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import oracledb
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, url_for

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(message)s")   # messages dans le Terminal

import db   # noqa: E402  (après load_dotenv)
import ia   # noqa: E402

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET") or os.urandom(16)

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]
LIGNES_VIDES = 2   # lignes libres sous la proposition de l'IA


# --- Écran 1 : le mois ------------------------------------------------

@app.get("/")
def accueil():
    mois = lire_mois(request.args.get("mois"))
    with db.transaction() as c:
        totaux = db.totaux_du_mois(c, mois)
        depenses = db.depenses_du_mois(c, mois)
        alertes = db.alertes_du_mois(c, mois)
    return render_template(
        "mois.html", mois=mois, depenses=depenses, alertes=alertes,
        totaux=[t for t in totaux if t["total"] or t["plafond"]],
        total=sum(t["total"] for t in totaux),
        precedent=(mois - timedelta(days=1)).replace(day=1),
        suivant=(mois + timedelta(days=32)).replace(day=1),
        mois_actuel=date.today().replace(day=1))


@app.post("/depenses/<int:id_depense>/supprimer")
def supprimer(id_depense):
    with db.transaction() as c:
        db.supprimer(c, id_depense)
    flash("Dépense supprimée.")
    return redirect(url_for("accueil", mois=request.form.get("mois")))


# --- Écran 2 : vérifier avant d'enregistrer ---------------------------

@app.post("/analyser")
def analyser():
    phrase = request.form.get("phrase", "").strip()[:500]
    with db.transaction() as c:
        categories = db.categories(c)

    lignes = []
    if phrase:
        try:
            lignes = ia.analyser(phrase, [k["nom"] for k in categories])
            if not lignes:
                flash("Aucune dépense trouvée dans cette phrase.")
        except ia.ErreurIA as erreur:
            flash("%s Tu peux remplir les lignes à la main." % erreur)

    ids = {k["nom"]: k["id_categorie"] for k in categories}
    lignes = [{
        "libelle": l["libelle"],
        "montant": "" if l["montant"] is None else dinars(l["montant"]),
        "id_categorie": ids.get(l["categorie"]),
        "date": l["date"].isoformat(),
        "a_completer": l["montant"] is None,
    } for l in lignes]
    return page_verifier(phrase, lignes, categories)


@app.post("/enregistrer")
def enregistrer():
    phrase = request.form.get("phrase", "").strip()[:500]
    with db.transaction() as c:
        categories = db.categories(c)
    saisies = [dict(zip(("libelle", "montant", "id_categorie", "date"), v)) for v in zip(
        request.form.getlist("libelle"), request.form.getlist("montant"),
        request.form.getlist("id_categorie"), request.form.getlist("date"))]
    # Une ligne laissée vide est ignorée
    saisies = [s for s in saisies if s["libelle"].strip() or s["montant"].strip()]

    ids_connus = {k["id_categorie"] for k in categories}
    lignes, correct = [], bool(saisies)
    if not saisies:
        flash("Il n'y a rien à enregistrer.")
    for s in saisies:
        try:
            ligne = {
                "libelle": s["libelle"].strip()[:80],
                "montant": lire_montant(s["montant"]),
                "id_categorie": int(s["id_categorie"]),
                "date": date.fromisoformat(s["date"]),
            }
            if not ligne["libelle"] or ligne["id_categorie"] not in ids_connus:
                raise ValueError
            lignes.append(ligne)
        except ValueError:
            s["a_completer"] = True
            correct = False
        s["id_categorie"] = int(s["id_categorie"]) if s["id_categorie"].isdigit() else None
    if not correct:
        if saisies:
            flash("Complète les cases en rouge : un libellé et un montant supérieur à 0.")
        return page_verifier(phrase, saisies, categories), 400

    with db.transaction() as c:
        db.enregistrer(c, phrase, lignes)
    flash("1 dépense enregistrée." if len(lignes) == 1
          else "%d dépenses enregistrées." % len(lignes))
    return redirect(url_for("accueil", mois=lignes[0]["date"].strftime("%Y-%m")))


def page_verifier(phrase, lignes, categories):
    vide = {"libelle": "", "montant": "", "id_categorie": None,
            "date": date.today().isoformat()}
    return render_template("verifier.html", phrase=phrase, categories=categories,
                           lignes=lignes + [vide] * LIGNES_VIDES)


# --- Écran 3 : les plafonds -------------------------------------------

@app.get("/plafonds")
def plafonds():
    with db.transaction() as c:
        return render_template("plafonds.html", categories=db.categories(c))


@app.post("/plafonds")
def enregistrer_plafonds():
    try:
        with db.transaction() as c:
            for k in db.categories(c):
                texte = request.form.get("plafond_%d" % k["id_categorie"], "").strip()
                nouveau = lire_montant(texte) if texte else None
                if nouveau != k["plafond"]:
                    db.fixer_plafond(c, k["id_categorie"], nouveau)
    except ValueError:
        flash("Un plafond doit être un nombre supérieur à 0, ou rester vide.")
    else:
        flash("Plafonds enregistrés.")
    return redirect(url_for("plafonds"))


# --- Outils -----------------------------------------------------------

def lire_mois(texte):
    try:
        return date.fromisoformat("%s-01" % texte)
    except ValueError:
        return date.today().replace(day=1)


def lire_montant(texte):
    """Accepte 12,500 comme 12.500. Lève ValueError si ce n'est pas un montant."""
    try:
        montant = Decimal(texte.strip().replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise ValueError(texte)
    if not montant.is_finite() or not Decimal("0.001") <= montant < 10_000_000:
        raise ValueError(texte)
    return montant.quantize(Decimal("0.001"))


@app.template_filter("dinars")
def dinars(montant):
    """1234.5 devient 1 234,500"""
    return "{:,.3f}".format(montant).replace(",", " ").replace(".", ",")


@app.template_filter("nom_mois")
def nom_mois(jour):
    return "%s %d" % (MOIS[jour.month - 1], jour.year)


@app.errorhandler(oracledb.DatabaseError)
def erreur_base(erreur):
    app.logger.error("Oracle : %s", erreur)
    return render_template("erreur.html", detail=str(erreur).splitlines()[0]), 500


if __name__ == "__main__":
    manquants = [v for v in ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN") if not os.getenv(v)]
    if manquants:
        raise SystemExit("À remplir dans le fichier .env : " + ", ".join(manquants))
    app.run(host="127.0.0.1", port=5050)
