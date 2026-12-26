"""Partie IA : transformer une phrase libre en lignes de dépenses.

Le modèle est déjà entraîné, on ne l'entraîne pas. On lui envoie la phrase
avec des consignes, il répond en JSON, et tout est vérifié ici avant
d'être montré à l'utilisateur.
"""
import json
import logging
import os
import re
import time
from datetime import date
from decimal import Decimal, InvalidOperation

import requests

CONSIGNES = """Tu extrais les dépenses d'une phrase écrite par un étudiant tunisien.
La phrase peut mélanger le français, l'arabe et le tunisien écrit en lettres latines
(3 = ع, 7 = ح, 9 = ق, 5 = خ).

Réponds uniquement avec un objet JSON de cette forme :
{"depenses": [{"libelle": "Taxi", "montant": 5, "unite": "DT",
               "categorie": "Transport", "date": "AAAA-MM-JJ"}]}

Règles :
- Une ligne par montant. "khobz w 7lib b 3dt" donne une seule ligne de 3 DT.
- "montant" est le nombre écrit dans la phrase, sans conversion.
- "unite" vaut "DT" ou "millimes". Un nombre sans unité à partir de 100 est en
  millimes (taxi 3500), sauf si ce serait absurde (loyer 450).
- "3 cafés à 2dt chacun" donne une ligne de 6 DT.
- "montant" vaut null si aucun prix n'est donné. N'invente jamais un prix.
- "categorie" est l'une de celles-ci, écrite exactement pareil : %(categories)s.
- Kahwa = boissons au café. Courses = épicerie, supermarché, marché.
  Restaurant = plats et sandwichs. Fac = livres, photocopies, fournitures.
  Factures = eau, électricité, internet, recharge téléphone.
- "date" : aujourd'hui est le %(aujourdhui)s. "lbere7", "elbere7" et "hier" = la veille.
- Retirer ou recevoir de l'argent n'est pas une dépense.
- S'il n'y a aucune dépense, réponds {"depenses": []}.
"""


class ErreurIA(Exception):
    """Message affichable tel quel à l'utilisateur."""


class ModeleIndisponible(ErreurIA):
    """Surcharge, lenteur ou quota : un autre modèle peut encore répondre."""


def analyser(phrase, categories, aujourdhui=None):
    """Renvoie une liste de dépenses proposées. Rien n'est enregistré ici."""
    aujourdhui = aujourdhui or date.today()
    reponse = _demander(phrase, categories, aujourdhui)
    return _verifier(reponse, categories, aujourdhui)


def _demander(phrase, categories, aujourdhui):
    """Essaie le modèle principal puis celui de secours, deux fois chacun."""
    modeles = [m for m in (os.getenv("IA_MODELE"), os.getenv("IA_MODELE_SECOURS")) if m]
    if not os.getenv("IA_URL") or not modeles:
        raise ErreurIA("L'IA n'est pas configurée (voir le fichier .env).")

    consignes = CONSIGNES % {
        "categories": ", ".join(categories),
        "aujourdhui": aujourdhui.isoformat(),
    }
    for essai, modele in enumerate(modeles * 2):
        if essai:
            time.sleep(2)
        debut = time.time()
        try:
            reponse = _appeler(modele, consignes, phrase)
            logging.info("IA : %s a répondu en %.1f s", modele, time.time() - debut)
            return reponse
        except ModeleIndisponible as erreur:
            logging.warning("IA : %s ne répond pas (%s)", modele, erreur)
            derniere = erreur
    raise derniere


def _appeler(modele, consignes, phrase):
    cle = os.getenv("IA_CLE", "").strip()
    try:
        r = requests.post(
            os.environ["IA_URL"].rstrip("/") + "/chat/completions",
            headers={"Authorization": "Bearer " + cle},
            json={
                "model": modele,
                "messages": [
                    {"role": "system", "content": consignes},
                    {"role": "user", "content": phrase},
                ],
                "response_format": {"type": "json_object"},
                "reasoning_effort": "low",   # tâche simple : réponse plus rapide
            },
            timeout=(10, 20),   # connexion, puis attente de la réponse
        )
    except requests.ReadTimeout:
        raise ModeleIndisponible("L'IA met trop de temps à répondre. Réessaie dans un moment.")
    except requests.RequestException as erreur:
        _journal(erreur, cle)
        raise ErreurIA("Impossible de joindre l'IA (détail dans le Terminal).")

    if r.status_code in (401, 403):
        raise ErreurIA("La clé de l'IA est refusée (IA_CLE dans le fichier .env).")
    if r.status_code == 429:
        raise ModeleIndisponible("Quota gratuit de l'IA atteint. Réessaie plus tard.")
    if r.status_code == 503:
        raise ModeleIndisponible("Les serveurs de l'IA sont surchargés. Réessaie dans quelques minutes.")
    if not r.ok:
        _journal(r.text[:500], cle)
        raise ErreurIA("L'IA a renvoyé une erreur (code %d)." % r.status_code)

    try:
        return r.json()["choices"][0]["message"]["content"] or ""
    except (ValueError, KeyError, IndexError, TypeError):
        raise ErreurIA("La réponse de l'IA est illisible.")


def _journal(detail, cle):
    """Écrit l'erreur dans le Terminal, sans jamais montrer la clé."""
    detail = str(detail)
    logging.error("IA : %s", detail.replace(cle, "***") if cle else detail)


def _verifier(reponse, categories, aujourdhui):
    """On ne fait pas confiance au modèle : chaque champ est contrôlé."""
    bloc = re.search(r"\{.*\}", reponse, re.DOTALL)
    try:
        lignes = json.loads(bloc.group())["depenses"]
        assert isinstance(lignes, list)
    except (AttributeError, ValueError, KeyError, TypeError, AssertionError):
        raise ErreurIA("La réponse de l'IA est illisible.")

    noms = {c.lower(): c for c in categories}
    resultat = []
    for ligne in lignes:
        if not isinstance(ligne, dict):
            continue
        categorie = str(ligne.get("categorie") or "").strip().lower()
        resultat.append({
            "libelle": str(ligne.get("libelle") or "").strip()[:80],
            "montant": _en_dinars(ligne.get("montant"), ligne.get("unite")),
            "categorie": noms.get(categorie, "Autre"),
            "date": _date_valide(ligne.get("date"), aujourdhui),
        })
    return resultat


def _en_dinars(montant, unite):
    """La conversion est faite ici : un modèle de langage calcule mal."""
    try:
        valeur = Decimal(str(montant).replace(",", "."))
    except InvalidOperation:
        return None
    if not valeur.is_finite() or valeur <= 0:
        return None
    if str(unite or "").lower().startswith("mil"):
        valeur /= 1000
    return valeur.quantize(Decimal("0.001"))


def _date_valide(texte, aujourdhui):
    try:
        jour = date.fromisoformat(str(texte))
    except ValueError:
        return aujourdhui
    return min(jour, aujourdhui)   # une dépense n'est jamais dans le futur
