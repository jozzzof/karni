-- =====================================================================
-- Karni : schema Oracle (19c ou plus recent)
-- A executer en mode script (F5 dans SQL Developer).
-- ATTENTION : ce script efface les tables de Karni avant de les recreer.
-- =====================================================================
SET SERVEROUTPUT ON

-- 0. Nettoyage, pour pouvoir relancer le script -------------------------
BEGIN
  FOR t IN (SELECT table_name FROM user_tables
             WHERE table_name IN ('ALERTE', 'DEPENSE', 'SAISIE', 'CATEGORIE')) LOOP
    EXECUTE IMMEDIATE 'DROP TABLE ' || t.table_name || ' CASCADE CONSTRAINTS PURGE';
  END LOOP;
END;
/

-- 1. Tables -------------------------------------------------------------
-- plafond NULL = pas de limite pour cette categorie
CREATE TABLE categorie (
  id_categorie NUMBER(4)    GENERATED ALWAYS AS IDENTITY
                            CONSTRAINT pk_categorie PRIMARY KEY,
  nom          VARCHAR2(30) NOT NULL
                            CONSTRAINT uq_cat_nom UNIQUE,
  plafond      NUMBER(10,3) CONSTRAINT ck_cat_plafond CHECK (plafond > 0)
);

-- La phrase tapee par l'utilisateur, gardee telle quelle
CREATE TABLE saisie (
  id_saisie NUMBER(8)          GENERATED ALWAYS AS IDENTITY
                               CONSTRAINT pk_saisie PRIMARY KEY,
  texte     VARCHAR2(500 CHAR) NOT NULL,
  saisi_le  TIMESTAMP          DEFAULT SYSTIMESTAMP NOT NULL
);

-- 3 decimales : 1 dinar = 1000 millimes
CREATE TABLE depense (
  id_depense   NUMBER(8)         GENERATED ALWAYS AS IDENTITY
                                 CONSTRAINT pk_depense PRIMARY KEY,
  id_saisie    NUMBER(8)         CONSTRAINT fk_dep_saisie REFERENCES saisie (id_saisie),
  id_categorie NUMBER(4)         NOT NULL
                                 CONSTRAINT fk_dep_cat REFERENCES categorie (id_categorie),
  libelle      VARCHAR2(80 CHAR) NOT NULL,
  montant      NUMBER(10,3)      NOT NULL
                                 CONSTRAINT ck_dep_montant CHECK (montant > 0),
  date_depense DATE              DEFAULT TRUNC(SYSDATE) NOT NULL
);

-- Une seule alerte par categorie et par mois (cle primaire)
CREATE TABLE alerte (
  id_categorie NUMBER(4)    CONSTRAINT fk_ale_cat REFERENCES categorie (id_categorie),
  mois         DATE         CONSTRAINT ck_ale_mois CHECK (mois = TRUNC(mois, 'MM')),
  total        NUMBER(12,3) NOT NULL,
  plafond      NUMBER(10,3) NOT NULL,
  CONSTRAINT pk_alerte PRIMARY KEY (id_categorie, mois)
);

-- 2. Index --------------------------------------------------------------
-- Couvre la somme faite par verifier_plafond : Oracle lit l'index seul,
-- sans aller chercher les lignes dans la table.
CREATE INDEX idx_dep_cat_date ON depense (id_categorie, date_depense, montant);

-- 3. Vue ----------------------------------------------------------------
CREATE OR REPLACE VIEW v_total_mois AS
  SELECT id_categorie,
         TRUNC(date_depense, 'MM') AS mois,
         SUM(montant)              AS total
    FROM depense
   GROUP BY id_categorie, TRUNC(date_depense, 'MM');

-- 4. Procedures ---------------------------------------------------------
-- Compare le total du mois au plafond, puis cree, met a jour ou retire
-- l'alerte. Pas de COMMIT : la transaction appartient a l'appelant.
CREATE OR REPLACE PROCEDURE verifier_plafond (
  p_id_categorie IN categorie.id_categorie%TYPE,
  p_date         IN DATE
) IS
  v_mois    DATE := TRUNC(p_date, 'MM');
  v_plafond categorie.plafond%TYPE;
  v_total   NUMBER;
BEGIN
  -- Le verrou fait passer une seule session a la fois par categorie.
  -- Sans lui, deux sessions pourraient calculer chacune un total incomplet.
  SELECT plafond INTO v_plafond
    FROM categorie
   WHERE id_categorie = p_id_categorie
     FOR UPDATE;

  -- Intervalle de dates et non TRUNC(date_depense) : l'index reste utilisable
  SELECT NVL(SUM(montant), 0) INTO v_total
    FROM depense
   WHERE id_categorie = p_id_categorie
     AND date_depense >= v_mois
     AND date_depense <  ADD_MONTHS(v_mois, 1);

  -- Si v_plafond est NULL, la comparaison vaut UNKNOWN : on passe au ELSE
  IF v_total > v_plafond THEN
    UPDATE alerte
       SET total = v_total, plafond = v_plafond
     WHERE id_categorie = p_id_categorie AND mois = v_mois;
    IF SQL%ROWCOUNT = 0 THEN
      INSERT INTO alerte (id_categorie, mois, total, plafond)
      VALUES (p_id_categorie, v_mois, v_total, v_plafond);
    END IF;
  ELSE
    DELETE FROM alerte
     WHERE id_categorie = p_id_categorie AND mois = v_mois;
  END IF;
END verifier_plafond;
/
SHOW ERRORS PROCEDURE verifier_plafond

-- Change un plafond et recontrole le mois en cours.
-- Les anciennes alertes gardent le plafond de leur epoque.
CREATE OR REPLACE PROCEDURE fixer_plafond (
  p_id_categorie IN categorie.id_categorie%TYPE,
  p_plafond      IN categorie.plafond%TYPE
) IS
BEGIN
  UPDATE categorie SET plafond = p_plafond WHERE id_categorie = p_id_categorie;
  IF SQL%ROWCOUNT = 0 THEN
    RAISE_APPLICATION_ERROR(-20001, 'Categorie ' || p_id_categorie || ' inexistante');
  END IF;
  verifier_plafond(p_id_categorie, SYSDATE);
END fixer_plafond;
/
SHOW ERRORS PROCEDURE fixer_plafond

-- 5. Trigger ------------------------------------------------------------
-- Trigger compose : verifier_plafond lit DEPENSE, ce qui donnerait
-- ORA-04091 (table mutante) dans un simple trigger de ligne.
-- On note donc les couples (categorie, mois) touches ligne par ligne,
-- et on les controle une seule fois a la fin de l'instruction.
CREATE OR REPLACE TRIGGER trg_depense_plafond
FOR INSERT OR DELETE OR UPDATE OF id_categorie, montant, date_depense ON depense
COMPOUND TRIGGER

  TYPE t_couple IS RECORD (
    id_categorie depense.id_categorie%TYPE,
    mois         DATE
  );
  TYPE t_couples IS TABLE OF t_couple INDEX BY VARCHAR2(20);
  g_couples t_couples;
  g_cle     VARCHAR2(20);

  PROCEDURE noter (p_id_categorie IN NUMBER, p_date IN DATE) IS
    v_cle VARCHAR2(20) := p_id_categorie || '-' || TO_CHAR(p_date, 'YYYYMM');
  BEGIN
    g_couples(v_cle).id_categorie := p_id_categorie;
    g_couples(v_cle).mois         := TRUNC(p_date, 'MM');
  END noter;

  AFTER EACH ROW IS
  BEGIN
    IF INSERTING OR UPDATING THEN
      noter(:NEW.id_categorie, :NEW.date_depense);
    END IF;
    IF UPDATING OR DELETING THEN      -- la depense a pu changer de mois
      noter(:OLD.id_categorie, :OLD.date_depense);
    END IF;
  END AFTER EACH ROW;

  AFTER STATEMENT IS
  BEGIN
    g_cle := g_couples.FIRST;
    WHILE g_cle IS NOT NULL LOOP
      verifier_plafond(g_couples(g_cle).id_categorie, g_couples(g_cle).mois);
      g_cle := g_couples.NEXT(g_cle);
    END LOOP;
  END AFTER STATEMENT;

END trg_depense_plafond;
/
SHOW ERRORS TRIGGER trg_depense_plafond

-- 6. Categories de depart -----------------------------------------------
-- Sans accents, pour eviter les problemes d'encodage de la console.
INSERT INTO categorie (nom, plafond) VALUES ('Kahwa', 60);
INSERT INTO categorie (nom, plafond) VALUES ('Courses', 250);
INSERT INTO categorie (nom, plafond) VALUES ('Restaurant', 100);
INSERT INTO categorie (nom, plafond) VALUES ('Transport', 80);
INSERT INTO categorie (nom, plafond) VALUES ('Loyer', NULL);
INSERT INTO categorie (nom, plafond) VALUES ('Factures', NULL);
INSERT INTO categorie (nom, plafond) VALUES ('Fac', NULL);
INSERT INTO categorie (nom, plafond) VALUES ('Pharmacie et docteur', NULL);
INSERT INTO categorie (nom, plafond) VALUES ('Loisirs', 50);
INSERT INTO categorie (nom, plafond) VALUES ('Autre', NULL);
COMMIT;

SELECT object_type, object_name, status
  FROM user_objects
 WHERE object_name IN ('CATEGORIE', 'SAISIE', 'DEPENSE', 'ALERTE', 'V_TOTAL_MOIS',
                       'VERIFIER_PLAFOND', 'FIXER_PLAFOND', 'TRG_DEPENSE_PLAFOND')
 ORDER BY object_type, object_name;
-- Attendu : 8 lignes, toutes VALID
