-- =====================================================================
-- Karni : tests du trigger et des contraintes
-- Tout est annule a la fin (ROLLBACK) : les depenses ne changent pas.
-- Les tests utilisent janvier et fevrier 2020 pour ne rien melanger.
-- Attendu : 9 lignes OK, aucun ECHEC.
-- =====================================================================
SET SERVEROUTPUT ON

DECLARE
  v_cat categorie.id_categorie%TYPE;
  v_dep depense.id_depense%TYPE;

  FUNCTION alerte_du (p_mois IN DATE) RETURN NUMBER IS   -- total de l'alerte, 0 sinon
    v_total NUMBER;
  BEGIN
    SELECT NVL(MAX(total), 0) INTO v_total
      FROM alerte WHERE id_categorie = v_cat AND mois = p_mois;
    RETURN v_total;
  END alerte_du;

  PROCEDURE verifier (p_nom IN VARCHAR2, p_obtenu IN NUMBER, p_attendu IN NUMBER) IS
  BEGIN
    IF p_obtenu = p_attendu THEN
      DBMS_OUTPUT.PUT_LINE('OK     ' || p_nom);
    ELSE
      DBMS_OUTPUT.PUT_LINE('ECHEC  ' || p_nom || ' : attendu ' || p_attendu
                           || ', obtenu ' || p_obtenu);
    END IF;
  END verifier;
BEGIN
  INSERT INTO categorie (nom, plafond) VALUES ('Test', 50)
  RETURNING id_categorie INTO v_cat;

  INSERT INTO depense (id_categorie, libelle, montant, date_depense)
  VALUES (v_cat, 'a', 50, DATE '2020-01-10');
  verifier('T1 total egal au plafond : pas d''alerte', alerte_du(DATE '2020-01-01'), 0);

  INSERT INTO depense (id_categorie, libelle, montant, date_depense)
  VALUES (v_cat, 'b', 0.5, DATE '2020-01-31')
  RETURNING id_depense INTO v_dep;
  verifier('T2 plafond depasse : alerte', alerte_du(DATE '2020-01-01'), 50.5);

  UPDATE depense SET montant = 10 WHERE id_depense = v_dep;
  verifier('T3 montant modifie : alerte mise a jour', alerte_du(DATE '2020-01-01'), 60);

  UPDATE depense SET date_depense = DATE '2020-02-01' WHERE id_depense = v_dep;
  verifier('T4 depense deplacee : alerte retiree', alerte_du(DATE '2020-01-01'), 0);

  -- Une seule instruction, deux lignes : echouerait avec un trigger de ligne
  INSERT INTO depense (id_categorie, libelle, montant, date_depense)
    SELECT v_cat, 'c', 30, DATE '2020-02-05' FROM dual
    UNION ALL
    SELECT v_cat, 'd', 30, DATE '2020-02-06' FROM dual;
  verifier('T5 insertion de deux lignes', alerte_du(DATE '2020-02-01'), 70);

  DELETE FROM depense WHERE id_categorie = v_cat AND libelle = 'c';
  verifier('T6 suppression : alerte retiree', alerte_du(DATE '2020-02-01'), 0);

  UPDATE categorie SET plafond = NULL WHERE id_categorie = v_cat;
  INSERT INTO depense (id_categorie, libelle, montant, date_depense)
  VALUES (v_cat, 'e', 9999, DATE '2020-02-07');
  verifier('T7 categorie sans plafond : pas d''alerte', alerte_du(DATE '2020-02-01'), 0);

  BEGIN
    INSERT INTO depense (id_categorie, libelle, montant) VALUES (v_cat, 'f', 0);
    DBMS_OUTPUT.PUT_LINE('ECHEC  T8 montant nul accepte');
  EXCEPTION
    WHEN OTHERS THEN
      verifier('T8 montant nul refuse (ORA-02290)', SQLCODE, -2290);
  END;

  BEGIN
    fixer_plafond(-1, 10);
    DBMS_OUTPUT.PUT_LINE('ECHEC  T9 categorie inexistante acceptee');
  EXCEPTION
    WHEN OTHERS THEN
      verifier('T9 categorie inexistante refusee (ORA-20001)', SQLCODE, -20001);
  END;
END;
/
ROLLBACK;
