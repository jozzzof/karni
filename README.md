# Karni

Un carnet de dépenses qu'on remplit en écrivant une phrase, comme on la dirait :

> elbere7 taxi 3500 w kahwa 2dt

L'IA propose les lignes (Taxi 3,500 DT, Kahwa 2,000 DT, datées d'hier), on les vérifie, puis Oracle les enregistre et signale les plafonds dépassés.

Le nom vient du carnet où l'épicier du quartier note les achats à crédit.

Projet de Base de données avancée 1, Master professionnel Génie logiciel, ISIMM, 2026-2027.
Kmala Youssef

- [Vidéo de démonstration](demo.mp4)
- [Rapport](docs/rapport.pdf)
- [Cahier des charges](docs/cahier_des_charges.pdf)

## Ce qui se passe quand on tape une phrase

1. `app.py` reçoit la phrase et la passe à `ia.py`.
2. `ia.py` l'envoie à un modèle de langage déjà entraîné, qui répond en JSON.
3. `ia.py` contrôle chaque champ : catégorie connue, montant positif, date pas dans le futur. Les millimes sont convertis ici, pas par le modèle.
4. L'écran de vérification s'affiche. Rien n'est encore enregistré.
5. Après confirmation, `db.py` insère la phrase et ses dépenses dans une seule transaction.
6. Le trigger `trg_depense_plafond` recalcule le total du mois et crée, met à jour ou retire l'alerte.

## Installation

Il faut Python 3.9 ou plus, et Oracle 19c ou plus. Avec l'image Docker `gvenzl/oracle-free` :

```
docker start oracle-bda
docker exec oracle-bda createAppUser karni MOT_DE_PASSE FREEPDB1
```

Dans SQL Developer, se connecter avec l'utilisateur `karni` (service `FREEPDB1`), puis exécuter en mode script (F5) :

1. `sql/01_schema.sql` : la dernière requête doit afficher 8 objets `VALID`
2. `sql/02_tests.sql` : 9 lignes `OK`
3. `sql/03_donnees_demo.sql` : facultatif, des dépenses inventées pour la démonstration

Ensuite, dans le dossier du projet :

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Remplir `.env` avec le mot de passe Oracle et une clé Gemini gratuite (https://aistudio.google.com), puis :

```
python app.py
```

L'application est sur http://127.0.0.1:5050

## Mesurer l'IA

```
python evaluation/evaluer.py
```

Le script teste les 39 phrases de `evaluation/phrases.json`, affiche le pourcentage de bonnes réponses et écrit le détail dans un fichier CSV. Pour comparer un autre modèle : `python evaluation/evaluer.py gemini-3.8-flash`.

Le fichier `evaluation/resultats_application.csv` contient les réponses obtenues dans l'application le 26 décembre 2026 : ces 39 phrases, plus une phrase avec « jeudi dernier », dont la bonne réponse dépend du jour du test.

## Limites

- Un seul utilisateur, sur sa machine : il n'y a pas de connexion par mot de passe.
- Avec l'offre gratuite de Gemini, Google peut utiliser les phrases envoyées pour améliorer ses produits. Il ne faut donc rien y écrire de confidentiel.
- Un modèle gratuit peut être surchargé. L'application essaie alors le modèle de secours (`IA_MODELE_SECOURS`).
- Sans internet, l'IA ne répond pas, mais on peut toujours remplir les lignes à la main.
