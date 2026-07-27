-- =====================================================================
-- Integrity and legality checks
--   sqlite3 insurance.db < sql/checks.sql
--
-- Sections 1 to 7 are blocking: any row they return is a defect, and
-- several of them are not merely data defects but unlawful states.
-- Section 8 lists business warnings. Section 9 reports the readings.
-- =====================================================================

.mode column
.headers on

.print '--- 1. v_pricing_dataset columns missing from the dictionary ---'
SELECT name AS column_name
  FROM pragma_table_info('v_pricing_dataset')
 WHERE name NOT IN (SELECT column_name FROM variable_dictionary);

.print ''
.print '--- 2. Dictionary entries with no matching column ---'
SELECT column_name
  FROM variable_dictionary
 WHERE column_name NOT LIKE '%.%'
   AND column_name NOT IN (SELECT name FROM pragma_table_info('v_pricing_dataset'));

.print ''
.print '--- 3. Roles ---'
SELECT role, COUNT(*) AS n FROM variable_dictionary GROUP BY role ORDER BY role;

.print ''
.print '--- 4. An unpriceable variable reached the pricing view ---'
-- Test-Achats for sex, Code civil article 16-13 for the genetic marker.
-- A tariff computed from either is not merely unfair, it is unlawful, and
-- an insurer using it would be selling a product it cannot defend.
SELECT name AS leaked_column
  FROM pragma_table_info('v_pricing_dataset')
 WHERE name IN ('sex', 'genetic_risk_marker', 'family_history_early_death',
                'gender', 'true_condition_count')
    OR name IN (SELECT name FROM pragma_table_info('borrower_unpriceable'));

.print ''
.print '--- 4b. Sex reaches the provisions view, and only that one ---'
-- The complement of the check above, and the reason it is separate.
-- Test-Achats governs what an individual is charged. It does not abolish
-- the fact that women live longer, and an insurer ignoring that in its
-- technical provisions would breach Solvency II from the other side. This
-- should return exactly one row.
SELECT 'v_technical_provisions' AS view_name, COUNT(*) AS has_sex_column
  FROM pragma_table_info('v_technical_provisions') WHERE name = 'sex';

.print ''
.print '--- 5. Medical data collected where the loi Lemoine forbids it ---'
SELECT COUNT(*) AS unlawful_declarations
  FROM health_declaration hd
  JOIN cover c ON c.id = hd.cover_id
 WHERE c.medical_questionnaire_allowed = 0;

.print ''
.print '--- 5b. Conditions declared despite the droit à l''oubli ---'
SELECT COUNT(*) AS forgotten_but_declared
  FROM health_declaration hd
  JOIN cover c ON c.id = hd.cover_id
  JOIN health_condition hc ON hc.code = hd.health_condition_code
  JOIN borrower_health_truth t ON t.borrower_id = c.borrower_id
                              AND t.health_condition_code = hd.health_condition_code
 WHERE hc.right_to_be_forgotten = 1
   AND t.treatment_ended_on IS NOT NULL
   AND julianday(hd.declared_on) - julianday(t.treatment_ended_on)
       > 365.25 * (SELECT value FROM legal_parameter WHERE code = 'RIGHT_TO_BE_FORGOTTEN_YEARS');

.print ''
.print '--- 6. Medical selection where it is forbidden ---'
-- A surpremium or a refusal on a cover with no questionnaire has no
-- lawful basis: there was nothing to underwrite on.
SELECT 'surpremium without a questionnaire' AS problem, COUNT(*) AS n
  FROM underwriting u JOIN cover c ON c.id = u.cover_id
 WHERE c.medical_questionnaire_allowed = 0 AND u.surpremium_pct > 0
UNION ALL
SELECT 'refusal without a questionnaire', COUNT(*)
  FROM underwriting u JOIN cover c ON c.id = u.cover_id
  JOIN underwriting_outcome o ON o.code = u.outcome_code
 WHERE c.medical_questionnaire_allowed = 0 AND o.covered = 0;

.print ''
.print '--- 6b. AERAS cap exceeded ---'
SELECT COUNT(*) AS above_the_aeras_ceiling
  FROM underwriting u
 WHERE u.aeras_applied = 1
   AND u.surpremium_pct > (SELECT value FROM legal_parameter
                            WHERE code = 'AERAS_SURPREMIUM_CAP_PCT') + 0.001;

.print ''
.print '--- 7. Structural coherence ---'
SELECT 'regime flag inconsistent with its two conditions' AS problem, COUNT(*) AS n
  FROM cover
 WHERE medical_questionnaire_allowed <> (1 - (lemoine_capital_ok * lemoine_age_ok))
UNION ALL
SELECT 'insured capital does not match amount x quotité', COUNT(*)
  FROM cover c JOIN loan l ON l.id = c.loan_id
 WHERE ABS(c.insured_capital - l.amount * c.quotite_pct / 100.0) > 0.01
UNION ALL
SELECT 'claim before the policy started', COUNT(*)
  FROM claim cl JOIN policy p ON p.cover_id = cl.cover_id
 WHERE cl.occurred_on < p.started_on
UNION ALL
SELECT 'cover with no underwriting decision', COUNT(*)
  FROM cover c WHERE NOT EXISTS (SELECT 1 FROM underwriting u WHERE u.cover_id = c.id)
UNION ALL
SELECT 'policy on a refused cover', COUNT(*)
  FROM policy p JOIN underwriting u ON u.cover_id = p.cover_id
  JOIN underwriting_outcome o ON o.code = u.outcome_code
 WHERE o.covered = 0;

.print ''
.print '--- 8. Business warnings (non-blocking) ---'
SELECT 'insured capital over 600k'              AS warning, COUNT(*) AS n FROM cover WHERE insured_capital > 600000
UNION ALL
SELECT 'age at loan end over 70',                        COUNT(*) FROM cover WHERE age_at_loan_end > 70
UNION ALL
SELECT 'final rate over 1% of capital',                  COUNT(*) FROM underwriting WHERE final_rate_pct > 1.0
UNION ALL
SELECT 'claim in the first six months',                  COUNT(*) FROM claim WHERE months_from_start <= 6
UNION ALL
SELECT 'borrower with four or more conditions',          COUNT(*) FROM (
    SELECT borrower_id FROM borrower_health_truth GROUP BY borrower_id HAVING COUNT(*) >= 4);

.print ''
.print '--- 9a. Class balance ---'
SELECT * FROM v_class_balance;

.print ''
.print '--- 9b. What the law costs, and the warning attached to reading it ---'
SELECT * FROM v_legal_blindness;

.print ''
.print '--- 9c. Why the insurer did not know ---'
SELECT * FROM v_non_disclosure;

.print ''
.print '--- 9d. Bunching around the Lemoine threshold ---'
SELECT * FROM v_threshold_bunching;

.print ''
.print '--- 9e. Who leaves ---'
SELECT * FROM v_substitution_selection;

.print ''
.print '--- 9f. Technical provisions, the one place sex is lawful ---'
SELECT * FROM v_technical_provisions WHERE split = 'train';

.print ''
.print '--- 10. Decision letters ---'
-- Two checks that are legal rather than editorial. A lender letter naming
-- a medical ground has breached confidentiality; an adverse letter with
-- no AERAS notice has removed the applicant's route to a re-examination.
SELECT 'letter without an underwriting decision' AS problem, COUNT(*) AS n
  FROM decision_letter l
 WHERE NOT EXISTS (SELECT 1 FROM underwriting u WHERE u.cover_id = l.cover_id)
UNION ALL
SELECT 'adverse letter without the AERAS route', COUNT(*)
  FROM decision_letter
 WHERE ground_code <> 'standard' AND mentions_aeras = 0
UNION ALL
SELECT 'lender letter naming a medical ground', COUNT(*)
  FROM decision_letter
 WHERE lender_text IS NOT NULL
   AND (lender_text LIKE '%médic%' OR lender_text LIKE '%santé%'
        OR lender_text LIKE '%maladie%' OR lender_text LIKE '%antécédent%'
        OR lender_text LIKE '%pathologie%' OR lender_text LIKE '%questionnaire%')
UNION ALL
SELECT 'letter naming a forgettable condition', COUNT(*)
  FROM decision_letter
 WHERE borrower_text LIKE '%cancer%' OR borrower_text LIKE '%hépatite%'
    OR lender_text LIKE '%cancer%' OR lender_text LIKE '%hépatite%'
UNION ALL
SELECT 'medical ground stated where no questionnaire was allowed', COUNT(*)
  FROM decision_letter l JOIN cover c ON c.id = l.cover_id
 WHERE c.medical_questionnaire_allowed = 0 AND l.ground_code <> 'standard';

.print ''
.print '--- 10b. Who wrote the letters ---'
SELECT decided_by, COUNT(*) AS n,
       ROUND(AVG(LENGTH(borrower_text))) AS mean_borrower_len,
       ROUND(AVG(LENGTH(lender_text))) AS mean_lender_len,
       SUM(mentions_aeras) AS with_aeras_route
  FROM decision_letter GROUP BY decided_by;
