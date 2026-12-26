-- =====================================================================
-- Karni : depenses inventees, pour la video de demonstration
-- A lancer une seule fois, sur une base vide. Cree 14 depenses :
-- 9 ce mois-ci (jusqu'a aujourd'hui) et 5 le mois dernier.
-- =====================================================================
DECLARE
  v_mois DATE := TRUNC(SYSDATE, 'MM');

  PROCEDURE ajouter (p_jour IN NUMBER, p_libelle IN VARCHAR2,
                     p_montant IN NUMBER, p_categorie IN VARCHAR2,
                     p_mois IN DATE DEFAULT v_mois) IS
  BEGIN
    INSERT INTO depense (id_categorie, libelle, montant, date_depense)
      SELECT id_categorie, p_libelle, p_montant,
             LEAST(p_mois + p_jour - 1, TRUNC(SYSDATE))   -- jamais dans le futur
        FROM categorie WHERE nom = p_categorie;
  END ajouter;
BEGIN
  ajouter(1,  'Loyer',              350,    'Loyer');
  ajouter(2,  'Courses de la semaine', 62.4, 'Courses');
  ajouter(3,  'Recharge telephone', 10,     'Factures');
  ajouter(5,  'Louage Gafsa',       28,     'Transport');
  ajouter(8,  'Louage retour',      28,     'Transport');
  ajouter(9,  'Makloub',            7.5,    'Restaurant');
  ajouter(12, 'Taxi',               6.2,    'Transport');
  ajouter(14, 'Photocopies',        3.6,    'Fac');
  ajouter(15, 'Kahwa',              2.2,    'Kahwa');

  ajouter(1,  'Loyer',              350,    'Loyer',      ADD_MONTHS(v_mois, -1));
  ajouter(4,  'Courses',            81.75,  'Courses',    ADD_MONTHS(v_mois, -1));
  ajouter(11, 'Facture internet',   35,     'Factures',   ADD_MONTHS(v_mois, -1));
  ajouter(18, 'Match au cafe',      5,      'Kahwa',      ADD_MONTHS(v_mois, -1));
  ajouter(23, 'Foot, part du terrain', 8,   'Loisirs',    ADD_MONTHS(v_mois, -1));
  COMMIT;
END;
/
