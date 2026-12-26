"""Mesure l'IA sur des phrases dont on connaît la bonne réponse.

Usage, depuis le dossier du projet :
    python evaluation/evaluer.py                     (modèle du fichier .env)
    python evaluation/evaluer.py gemini-3.8-flash    (un autre modèle, pour comparer)
Écrit le détail dans evaluation/resultats_<modèle>.csv
"""
import csv
import json
import os
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
sys.path.insert(0, str(DOSSIER.parent))

from dotenv import load_dotenv   # noqa: E402

load_dotenv(DOSSIER.parent / ".env")
if len(sys.argv) > 1:
    os.environ["IA_MODELE"] = sys.argv[1]
os.environ.pop("IA_MODELE_SECOURS", None)   # un score doit porter sur un seul modèle
import ia   # noqa: E402

CATEGORIES = ["Kahwa", "Courses", "Restaurant", "Transport", "Loyer", "Factures",
              "Fac", "Pharmacie et docteur", "Loisirs", "Autre"]
PAUSE = 7   # secondes entre deux appels, pour respecter le quota gratuit


def trier(lignes):
    return sorted(lignes, key=str)


def main():
    aujourdhui = date.today()
    modele = os.getenv("IA_MODELE", "aucun")
    print("Modèle testé : %s\n" % modele)
    cas = json.loads((DOSSIER / "phrases.json").read_text(encoding="utf-8"))
    score = {"montants": 0, "categories": 0, "dates": 0, "tout": 0}
    details, pannes = [], 0

    for i, c in enumerate(cas):
        if i:
            time.sleep(PAUSE)
        attendu = [(None if m is None else Decimal(str(m)).quantize(Decimal("0.001")),
                    k, aujourdhui + timedelta(days=j)) for m, k, j in c["attendu"]]
        try:
            obtenu = [(l["montant"], l["categorie"], l["date"])
                      for l in ia.analyser(c["phrase"], CATEGORIES, aujourdhui)]
        except ia.ErreurIA as erreur:
            pannes += 1
            print("PANNE  %s (%s)" % (c["phrase"], erreur))
            continue

        justes = {nom: trier(l[k] for l in obtenu) == trier(l[k] for l in attendu)
                  for k, nom in enumerate(("montants", "categories", "dates"))}
        justes["tout"] = trier(obtenu) == trier(attendu)
        for nom, juste in justes.items():
            score[nom] += juste
        print("%s  %s" % ("OK    " if justes["tout"] else "ERREUR", c["phrase"]))
        details.append([c["phrase"], "oui" if justes["tout"] else "non",
                        *(" + ".join("%s %s %s" % l for l in x) or "aucune dépense"
                          for x in (attendu, obtenu))])

    with open(DOSSIER / ("resultats_%s.csv" % modele.replace("/", "_")), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["phrase", "juste", "attendu", "obtenu"])
        w.writerows(details)

    n = len(details)
    print("\n%d phrases testées, %d pannes (non comptées)" % (n, pannes))
    if n:
        for nom, titre in (("montants", "Montants justes"), ("categories", "Catégories justes"),
                           ("dates", "Dates justes"), ("tout", "Phrases entièrement justes")):
            print("%-28s %3d/%d  (%d %%)" % (titre, score[nom], n, round(100 * score[nom] / n)))


if __name__ == "__main__":
    main()
