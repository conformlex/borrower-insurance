-- =====================================================================
-- Reference data
-- =====================================================================
-- Legal parameters, rating factors and the risk table. The legal numbers
-- carry their source; the risk factors are plausible orders of magnitude
-- for a French borrower-insurance portfolio and are not taken from any
-- insurer's tariff.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Legal parameters
-- ---------------------------------------------------------------------
-- These live in the database rather than in the code because they are
-- exactly the numbers a legislature moves. Putting them in a table means
-- the question "what would happen if the Lemoine threshold were 150,000
-- instead of 200,000" is one UPDATE and one rebuild, rather than a grep.

INSERT INTO legal_parameter (code, label, value, unit, source, in_force_from) VALUES
('LEMOINE_CAPITAL_THRESHOLD', 'Insured capital at or under which no medical questionnaire may be required',
 200000, 'EUR', 'Loi n° 2022-270 du 28 février 2022 (loi Lemoine), article 6', '2022-06-01'),
('LEMOINE_AGE_AT_END', 'Age the borrower must not have reached at the end of the loan for the questionnaire ban to apply',
 60, 'years', 'Loi n° 2022-270 du 28 février 2022 (loi Lemoine), article 6', '2022-06-01'),
('RIGHT_TO_BE_FORGOTTEN_YEARS', 'Years after the end of treatment beyond which a cancer or hepatitis C must not be declared',
 5, 'years', 'Loi n° 2022-270 du 28 février 2022, réduisant le délai de 10 à 5 ans', '2022-03-02'),
('AERAS_SURPREMIUM_CAP_PCT', 'Maximum surpremium, as a percentage of the base rate, for an applicant in the AERAS grid',
 100, 'percent', 'Convention AERAS, grille de référence', '2007-01-06'),
('TEST_ACHATS_UNISEX', 'Sex may not differentiate premiums or benefits (1 = in force)',
 1, 'boolean', 'CJUE, 1er mars 2011, Association belge des Consommateurs Test-Achats, C-236/09', '2012-12-21'),
('GENETIC_TESTING_PROHIBITED', 'Predictive genetic testing may not be used in insurance at all (1 = in force)',
 1, 'boolean', 'Code civil article 16-13 ; Code de la santé publique article L1141-1', '2004-08-06');

-- ---------------------------------------------------------------------
-- Occupations
-- ---------------------------------------------------------------------
-- Lawful rating factors, every one of them. They are also where a banned
-- variable comes back: occupation is correlated with sex in the French
-- labour market strongly enough that a model denied `sex` can recover a
-- good deal of it from this column alone. That is not a defect of the
-- column and cannot be fixed by removing it — the correlation is the
-- labour market.

INSERT INTO occupation (code, label, category, mortality_factor, incapacity_factor, manual_work) VALUES
('EXEC_MGMT',     'Cadre dirigeant',                    'executive',      0.82, 0.70, 0),
('EXEC_ENG',      'Ingénieur, cadre technique',         'executive',      0.85, 0.72, 0),
('TEACHER',       'Enseignant',                         'public_sector',  0.86, 0.88, 0),
('NURSE',         'Infirmier, aide-soignant',           'intermediate',   1.05, 1.42, 0),
('CIVIL_SERVANT', 'Fonctionnaire de catégorie B ou C',  'public_sector',  0.95, 1.05, 0),
('CLERICAL',      'Employé administratif',              'employee',       1.00, 1.00, 0),
('RETAIL',        'Employé de commerce',                'employee',       1.08, 1.12, 0),
('DRIVER',        'Conducteur routier',                 'manual',         1.46, 1.68, 1),
('CONSTRUCTION',  'Ouvrier du bâtiment',                'manual',         1.52, 1.95, 1),
('FARM',          'Exploitant agricole',                'self_employed',  1.38, 1.72, 1),
('CRAFTSMAN',     'Artisan',                            'self_employed',  1.24, 1.55, 1),
('SHOPKEEPER',    'Commerçant',                         'self_employed',  1.12, 1.20, 0),
('LIBERAL',       'Profession libérale',                'self_employed',  0.88, 0.82, 0),
('SECURITY',      'Agent de sécurité, forces de l''ordre', 'public_sector', 1.30, 1.48, 1);

-- ---------------------------------------------------------------------
-- Guarantees
-- ---------------------------------------------------------------------

INSERT INTO guarantee (code, label, mandatory) VALUES
('DEATH', 'Décès',                                          1),
('PTIA',  'Perte totale et irréversible d''autonomie',      1),
('ITT',   'Incapacité temporaire totale de travail',        0),
('IPT',   'Invalidité permanente totale',                   0);

-- ---------------------------------------------------------------------
-- Health conditions
-- ---------------------------------------------------------------------
-- `right_to_be_forgotten` marks the two families the loi Lemoine covers:
-- cancer and hepatitis C. Five years after the end of treatment they must
-- not be declared, must not be asked about, and must not be priced. The
-- risk they carry does not fall to zero on that anniversary — the law is
-- not a clinical claim, it is a decision about who bears a cost.
--
-- `aeras_grid` marks the conditions for which the AERAS convention caps
-- the surpremium. Everything else is priced freely.

INSERT INTO health_condition (code, label, system, mortality_factor, incapacity_factor, right_to_be_forgotten, aeras_grid) VALUES
('BREAST_CANCER',    'Cancer du sein traité',              'oncology',        2.60, 2.10, 1, 1),
('PROSTATE_CANCER',  'Cancer de la prostate traité',       'oncology',        2.10, 1.70, 1, 1),
('COLON_CANCER',     'Cancer colorectal traité',           'oncology',        3.10, 2.40, 1, 1),
('MELANOMA',         'Mélanome traité',                    'oncology',        2.30, 1.60, 1, 1),
('LEUKAEMIA',        'Leucémie traitée',                   'oncology',        3.80, 3.10, 1, 1),
('HEPATITIS_C',      'Hépatite C guérie',                  'infectious',      1.75, 1.55, 1, 1),
('HIV',              'Infection par le VIH contrôlée',     'infectious',      2.05, 1.80, 0, 1),
('DIABETES_1',       'Diabète de type 1',                  'metabolic',       2.20, 2.35, 0, 1),
('DIABETES_2',       'Diabète de type 2',                  'metabolic',       1.55, 1.70, 0, 1),
('CORONARY',         'Maladie coronarienne',               'cardiovascular',  2.90, 2.45, 0, 1),
('HYPERTENSION',     'Hypertension artérielle traitée',    'cardiovascular',  1.28, 1.18, 0, 0),
('STROKE_HISTORY',   'Antécédent d''accident vasculaire cérébral', 'neurological', 3.20, 3.60, 0, 1),
('ASTHMA_SEVERE',    'Asthme sévère',                      'respiratory',     1.35, 1.60, 0, 0),
('COPD',             'BPCO',                               'respiratory',     2.15, 2.30, 0, 1),
('DEPRESSION',       'Épisode dépressif caractérisé',      'psychiatric',     1.42, 2.80, 0, 0),
('BIPOLAR',          'Trouble bipolaire',                  'psychiatric',     1.95, 3.40, 0, 1),
('BACK_CHRONIC',     'Lombalgie chronique',                'musculoskeletal', 1.05, 2.60, 0, 0),
('MS',               'Sclérose en plaques',                'neurological',    2.40, 4.20, 0, 1);

-- ---------------------------------------------------------------------
-- Claim types
-- ---------------------------------------------------------------------
-- Two settlement shapes, and the difference matters more than it looks.
-- Death and PTIA repay the outstanding capital in one payment and end the
-- policy. ITT and IPT pay the monthly instalment for as long as the
-- incapacity lasts, which is a annuity the insurer did not price as one.

INSERT INTO claim_type (code, label, settlement, terminates_policy) VALUES
('DEATH', 'Décès',                                       'capital',     1),
('PTIA',  'Perte totale et irréversible d''autonomie',   'capital',     1),
('IPT',   'Invalidité permanente totale',                'instalments', 0),
('ITT',   'Incapacité temporaire totale de travail',     'instalments', 0);

-- ---------------------------------------------------------------------
-- Underwriting outcomes
-- ---------------------------------------------------------------------
-- `covered = 0` is the outcome the whole body of law in the schema header
-- exists to make rarer. Before the droit à l'oubli, a refusal at 34 for a
-- leukaemia treated at 19 was routine, and it did not mean no insurance —
-- it meant no mortgage.

INSERT INTO underwriting_outcome (code, label, covered) VALUES
('STANDARD',    'Acceptation aux conditions standard',        1),
('SURPREMIUM',  'Acceptation avec surprime',                  1),
('EXCLUSION',   'Acceptation avec exclusion de garantie',     1),
('AERAS_CAPPED','Acceptation AERAS, surprime plafonnée',      1),
('ADJOURNED',   'Ajournement, réexamen ultérieur',            0),
('REFUSED',     'Refus de garantie',                          0);

-- ---------------------------------------------------------------------
-- Variable dictionary
-- ---------------------------------------------------------------------
-- Drives the export and keeps outcome information out of the rating
-- factors. Every column of v_pricing_dataset appears here exactly once.
--
-- Table-qualified entries describe values held OUTSIDE the pricing view
-- on purpose: the variables the law forbids pricing on, and the ground
-- truth about health that only exists because the data is synthetic.

INSERT INTO variable_dictionary (column_name, label, data_type, role, categories, unit, description) VALUES
-- meta ----------------------------------------------------------------
('cover_id', 'Cover id', 'integer', 'meta', NULL, NULL, 'Primary key. One row per insured borrower per loan.'),
('cover_reference', 'Cover reference', 'text', 'meta', NULL, NULL, 'Business reference, CVR-YYYY-NNNNNN.'),
('loan_reference', 'Loan reference', 'text', 'meta', NULL, NULL, 'The mortgage. Two covers may share one.'),
('borrower_reference', 'Borrower reference', 'text', 'meta', NULL, NULL, 'The insured person.'),
('signed_on', 'Signature date', 'date', 'meta', NULL, NULL, 'Date the loan was signed; the observation point for age and capital.'),
('split', 'Train/val/test split', 'category', 'meta', 'train|val|test', NULL, 'Partition, assigned to the LOAN and inherited by both its covers: two borrowers on one mortgage must not land on opposite sides of the wall.'),

-- the operation -------------------------------------------------------
('loan_amount', 'Loan amount', 'numeric', 'feature', NULL, 'EUR', 'Capital borrowed.'),
('term_months', 'Loan term', 'integer', 'feature', NULL, 'months', 'Duration of the loan.'),
('loan_rate_pct', 'Loan nominal rate', 'numeric', 'feature', NULL, 'percent', 'Nominal rate of the mortgage itself.'),
('property_type', 'Property type', 'category', 'feature', 'primary_residence|secondary_residence|rental', NULL, 'What the property is for.'),
('borrower_count', 'Borrowers on the loan', 'integer', 'feature', NULL, NULL, 'One or two. Two is the lever: splitting the cover puts each below a threshold neither would clear alone.'),
('quotite_pct', 'Quotité', 'numeric', 'feature', NULL, 'percent', 'Share of the loan this borrower insures.'),
('insured_capital', 'Insured capital', 'numeric', 'feature', NULL, 'EUR', 'Loan amount times quotité. The quantity the loi Lemoine threshold is tested against.'),
('age_at_signature', 'Age at signature', 'integer', 'feature', NULL, 'years', 'A lawful and very strong rating factor.'),
('age_at_loan_end', 'Age at loan end', 'integer', 'feature', NULL, 'years', 'The second loi Lemoine condition is tested against this.'),
('capital_to_income', 'Capital to income', 'numeric', 'feature', NULL, NULL, 'Insured capital over annual income.'),

-- the person, within the law ------------------------------------------
('occupation_code', 'Occupation', 'category', 'feature', NULL, NULL, 'A lawful rating factor, and the main route by which sex re-enters a unisex tariff. The correlation is the labour market and cannot be removed by dropping the column.'),
('occupation_category', 'Occupation category', 'category', 'feature', NULL, NULL, 'Coarser grouping of the trade.'),
('manual_work', 'Manual trade', 'boolean', 'feature', NULL, NULL, 'Carries an incapacity risk largely independent of mortality.'),
('smoker', 'Smoker', 'boolean', 'feature', NULL, NULL, 'Declared, lawful, and one of the strongest single predictors in the file.'),
('bmi', 'Body mass index', 'numeric', 'feature', NULL, 'kg/m2', 'Declared. Lawful, and correlated with several things that are not.'),
('hazardous_sport', 'Hazardous sport', 'boolean', 'feature', NULL, NULL, 'Climbing, diving, motor sport. Explicitly rated in real contracts.'),
('annual_income', 'Annual income', 'numeric', 'feature', NULL, 'EUR', 'Declared gross annual income.'),

-- the legal regime ----------------------------------------------------
('medical_questionnaire_allowed', 'Questionnaire allowed', 'boolean', 'feature', NULL, NULL, 'Whether the loi Lemoine permitted any medical selection. A feature, and a strange one: it tells the model how much it is allowed to know about this row. Withholding it makes the model worse on both segments at once.'),
('lemoine_capital_ok', 'Under the Lemoine capital threshold', 'boolean', 'feature', NULL, NULL, 'Insured capital at or under the statutory threshold.'),
('lemoine_age_ok', 'Under the Lemoine age condition', 'boolean', 'feature', NULL, NULL, 'Loan ends before the borrower reaches the statutory age.'),

-- what was declared, if asking was lawful ------------------------------
('declared_condition_count', 'Declared conditions', 'integer', 'feature', NULL, NULL, 'How many health conditions were declared. Structurally zero where the questionnaire was forbidden, which is an instruction rather than missing data.'),
('declared_worst_mortality_factor', 'Worst declared mortality factor', 'numeric', 'feature', NULL, NULL, 'Largest mortality multiplier among declared conditions, 1.0 if none.'),
('declared_worst_incapacity_factor', 'Worst declared incapacity factor', 'numeric', 'feature', NULL, NULL, 'Largest incapacity multiplier among declared conditions, 1.0 if none.'),
('declared_aeras_conditions', 'Declared AERAS conditions', 'integer', 'feature', NULL, NULL, 'Declared conditions falling in the AERAS reference grid.'),
('guarantee_count', 'Guarantees taken', 'integer', 'feature', NULL, NULL, 'Number of guarantees on the cover.'),
('incapacity_cover', 'Incapacity guarantees', 'integer', 'feature', NULL, NULL, 'Whether ITT or IPT were taken. They pay instalments rather than capital, which is a different liability.'),

-- what the incumbent tariff did ---------------------------------------
('underwriting_outcome', 'Underwriting outcome', 'category', 'target', NULL, NULL, 'What the existing tariff decided. Meta rather than feature: it is the comparator a new model must beat, and feeding it in produces a model that reproduces it.'),
('surpremium_pct', 'Surpremium', 'numeric', 'target', NULL, 'percent', 'Loading applied by the incumbent, as a percentage of the base rate.'),
('aeras_applied', 'AERAS applied', 'boolean', 'target', NULL, NULL, 'Whether the AERAS convention governed the decision.'),
('aeras_capped', 'AERAS cap binding', 'boolean', 'target', NULL, NULL, 'Whether the surpremium was reduced to the AERAS ceiling. The gap between what was charged and what would have been charged is the mutualised cost.'),
('base_rate_pct', 'Base rate', 'numeric', 'target', NULL, 'percent', 'Annual rate before loading, as a percentage of initial insured capital.'),
('final_rate_pct', 'Final rate', 'numeric', 'target', NULL, 'percent', 'Annual rate actually charged.'),
('exposure_months', 'Potential exposure', 'integer', 'feature', NULL, 'months', 'Months from signature to the observation date, capped by the term. Independent of what happened: this is what a frequency model offsets on.'),
('months_in_force', 'Months in force', 'integer', 'target', NULL, 'months', 'Realised exposure, truncated AT the claim. An OUTCOME, not a rating factor: offsetting a frequency model on it teaches the model that short policies claim.'),
('premiums_collected', 'Premiums collected', 'numeric', 'target', NULL, 'EUR', 'Total premium received over the life of the policy. An outcome — it depends on the rate charged and on how long the cover lasted.'),

-- targets --------------------------------------------------------------
('end_reason', 'Reason the policy ended', 'category', 'target', 'claim|substitution|loan_repaid|term|lapse_non_payment', NULL, 'How the cover ended. Substitution is the selection engine the loi Lemoine created.'),
('substituted', 'Left for another insurer', 'boolean', 'target', NULL, NULL, 'The healthy shop around and leave; the impaired cannot and stay.'),
('claim_occurred', 'Any claim', 'boolean', 'target', NULL, NULL, 'Whether any guarantee was called.'),
('claim_capital', 'Capital claim', 'boolean', 'target', NULL, NULL, 'Death or PTIA: repays the outstanding capital and ends the policy.'),
('claim_incapacity', 'Incapacity claim', 'boolean', 'target', NULL, NULL, 'ITT or IPT: pays instalments for as long as the incapacity lasts.'),
('amount_paid', 'Amount paid', 'numeric', 'target', NULL, 'EUR', 'Total settled on the cover.'),
('claim_type_code', 'Claim type', 'category', 'target', 'DEATH|PTIA|ITT|IPT', NULL, 'Which guarantee was called.'),
('claim_months_from_start', 'Months to claim', 'integer', 'target', NULL, 'months', 'Time from inception to the claim.'),
('loss_ratio', 'Loss ratio', 'numeric', 'target', NULL, NULL, 'Claims over premiums for this cover. Meaningless per row and the only thing that matters in aggregate.'),

-- held outside the pricing view ----------------------------------------
('borrower_unpriceable.sex', 'Sex', 'category', 'unpriceable', 'M|F', NULL, 'Banned from differentiating premiums by Test-Achats (CJEU C-236/09) since 21 December 2012. NOT banned from reserving: v_technical_provisions uses it, because the ruling is about what an individual is charged and not about actuarial science.'),
('borrower_unpriceable.genetic_risk_marker', 'Genetic risk marker', 'boolean', 'unpriceable', NULL, NULL, 'Prohibited outright by Code civil article 16-13. Unlike sex, it may not be used for anything, which is why it is absent from the provisions view as well.'),
('borrower_unpriceable.family_history_early_death', 'Family history of early death', 'boolean', 'unpriceable', NULL, NULL, 'Lawful to ask in a questionnaire and routinely asked. Destroyed along with everything else where the loi Lemoine applies.'),
('borrower_health_truth.health_condition_code', 'True health conditions', 'category', 'unpriceable', NULL, NULL, 'What the borrower actually has. The insurer learns a subset, and which subset is decided by law rather than by underwriting policy.'),
('claim.caused_by_undisclosed', 'Claim caused by an undisclosed condition', 'boolean', 'unpriceable', NULL, NULL, 'Available only because the data is synthetic. An insurer sees the claim, never the counterfactual.');
