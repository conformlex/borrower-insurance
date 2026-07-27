-- =====================================================================
-- French mortgage borrower insurance (assurance emprunteur), synthetic
-- Purpose : price a risk under a body of law that names true predictors
--           and forbids their use, and measure what that costs and who
--           pays for it
-- Engine  : SQLite
-- =====================================================================
-- Conventions:
--   * dates as ISO-8601 TEXT ('YYYY-MM-DD')
--   * booleans as INTEGER 0/1
--   * money in euros, NUMERIC
--   * rates as an annual percentage of the initial insured capital,
--     which is how French borrower insurance is actually quoted
--
-- French terms are kept because they have no English equivalent and
-- because each names a specific legal instrument: the *quotité* is the
-- share of the loan a given borrower insures, *ITT* is temporary total
-- incapacity for work, *IPT* is permanent partial invalidity, *PTIA* is
-- total and irreversible loss of autonomy, and *AERAS* is the convention
-- governing applicants with an aggravated health risk.
--
-- ---------------------------------------------------------------------
-- HOW THIS DIFFERS FROM THE OTHER THREE IN THIS FAMILY
-- ---------------------------------------------------------------------
-- Credit scoring excludes protected attributes and stops. Recruitment
-- excludes them from the model but retains them to prove the absence of
-- disparate impact. Ward medicine treats them as physiology and uses
-- them, because a model blind to age and sex is a worse model.
--
-- Insurance is different again, and in a way that inverts the question.
-- Differentiating between risks is not a failure mode here; it is the
-- product. An insurer that charged everyone the same price would not be
-- fair, it would be insolvent, because the good risks would leave and the
-- bad ones would stay. Solvency II requires the price to be adequate.
--
-- And yet the law reaches in and names variables that genuinely predict
-- the risk, and forbids their use anyway. Not because they are bad
-- predictors — because using them would put insurance, and therefore
-- housing, out of reach of people who have already had enough happen to
-- them. Four instruments do this, by four different mechanisms:
--
--   TEST-ACHATS  CJEU C-236/09, in force 21 December 2012. Sex may not
--                differentiate premiums. Women live longer; the ban costs
--                accuracy and is not in dispute.
--
--   LOI LEMOINE  28 February 2022. No medical questionnaire at all when
--                the insured capital is at or under 200,000 EUR per
--                borrower AND the loan ends before the borrower's 60th
--                birthday. The insurer is legally BLINDED, on a segment
--                the borrower can choose to fall into.
--
--   DROIT A L'OUBLI  A cancer or hepatitis C whose treatment ended more
--                than five years ago must not be declared, must not be
--                asked about, and must not be priced. The information
--                exists; using it is unlawful.
--
--   AERAS        Surpremiums capped and partly mutualised for applicants
--                with an aggravated health risk who fall outside the
--                above.
--
-- Only one of these looks like the other repositories in this family. The
-- rest are the state deciding that some true things must not be priced,
-- and that the cost of not pricing them is to be spread over everyone.
-- This repository does not take a position on whether that is right. It
-- measures what it costs, who pays, and how much of the banned variable
-- the model reconstructs regardless.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 1. LEGAL PARAMETERS
-- ---------------------------------------------------------------------
-- In the database rather than in the code, because these are the numbers
-- that move when a law changes, and a repository about legal constraints
-- should be able to show the effect of moving them.

CREATE TABLE legal_parameter (
    code            TEXT PRIMARY KEY,
    label           TEXT NOT NULL,
    value           NUMERIC NOT NULL,
    unit            TEXT NOT NULL,
    source          TEXT NOT NULL,
    in_force_from   TEXT NOT NULL
);

-- ---------------------------------------------------------------------
-- 2. REFERENCE DATA
-- ---------------------------------------------------------------------

CREATE TABLE occupation (
    code                TEXT PRIMARY KEY,
    label               TEXT NOT NULL,
    category            TEXT NOT NULL CHECK (category IN
                          ('executive', 'intermediate', 'employee', 'manual',
                           'self_employed', 'public_sector', 'other')),
    -- Relative mortality and incapacity risk of the trade. LAWFUL to use:
    -- occupation is a permitted rating factor. It is also correlated with
    -- sex and with income, which is how a banned variable gets back in.
    mortality_factor    NUMERIC NOT NULL CHECK (mortality_factor > 0),
    incapacity_factor   NUMERIC NOT NULL CHECK (incapacity_factor > 0),
    -- Manual trades carry an ITT risk that has nothing to do with
    -- mortality: a roofer with a bad back cannot roof.
    manual_work         INTEGER NOT NULL DEFAULT 0 CHECK (manual_work IN (0, 1)),
    active              INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE guarantee (
    code        TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    -- Whether the guarantee is compulsory for a mortgage in practice.
    -- Death and PTIA are; ITT and IPT are demanded by most lenders.
    mandatory   INTEGER NOT NULL CHECK (mandatory IN (0, 1)),
    active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE health_condition (
    code                TEXT PRIMARY KEY,
    label               TEXT NOT NULL,
    system              TEXT NOT NULL CHECK (system IN
                          ('cardiovascular', 'oncology', 'metabolic',
                           'respiratory', 'psychiatric', 'musculoskeletal',
                           'infectious', 'neurological')),
    -- Multiplier on the baseline risk. This is the true effect, which the
    -- insurer only learns about if it is allowed to ask.
    mortality_factor    NUMERIC NOT NULL CHECK (mortality_factor > 0),
    incapacity_factor   NUMERIC NOT NULL CHECK (incapacity_factor > 0),
    -- Whether the DROIT A L'OUBLI applies once treatment ended long
    -- enough ago. Cancer and hepatitis C, and nothing else.
    right_to_be_forgotten INTEGER NOT NULL DEFAULT 0
                          CHECK (right_to_be_forgotten IN (0, 1)),
    -- Whether the condition falls in the AERAS grid, which caps what may
    -- be charged for it.
    aeras_grid          INTEGER NOT NULL DEFAULT 0 CHECK (aeras_grid IN (0, 1)),
    active              INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE claim_type (
    code        TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    -- Death and PTIA pay the outstanding capital; ITT and IPT pay
    -- instalments, which is a completely different liability profile and
    -- the reason they are modelled separately.
    settlement  TEXT NOT NULL CHECK (settlement IN ('capital', 'instalments')),
    terminates_policy INTEGER NOT NULL CHECK (terminates_policy IN (0, 1)),
    active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE underwriting_outcome (
    code        TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    -- Whether cover was granted at all. A refusal is the outcome the
    -- entire body of law above exists to make rarer.
    covered     INTEGER NOT NULL CHECK (covered IN (0, 1)),
    active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

-- ---------------------------------------------------------------------
-- 3. BORROWER
-- ---------------------------------------------------------------------
-- Age and occupation are lawful rating factors and live here. Sex does
-- not: see the next table, and the note attached to it.

CREATE TABLE borrower (
    id                  INTEGER PRIMARY KEY,
    reference           TEXT NOT NULL UNIQUE,        -- EMP-0000123
    birth_date          TEXT NOT NULL,
    occupation_code     TEXT NOT NULL REFERENCES occupation(code),
    -- Declared at application, lawful to use, and a genuine risk factor.
    smoker              INTEGER NOT NULL CHECK (smoker IN (0, 1)),
    -- Body mass index, declared. Lawful, and one of the strongest legal
    -- proxies for things that are not.
    bmi                 NUMERIC CHECK (bmi IS NULL OR bmi BETWEEN 12 AND 70),
    -- Practised sports that carry an accepted loading (climbing, diving,
    -- motor sport). Lawful and explicitly rated in real contracts.
    hazardous_sport     INTEGER NOT NULL DEFAULT 0 CHECK (hazardous_sport IN (0, 1)),
    annual_income       NUMERIC NOT NULL CHECK (annual_income > 0),
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- 4. WHAT MAY NOT BE PRICED
-- ---------------------------------------------------------------------
-- This table is not "protected attributes" in the sense the recruitment
-- sibling uses. Every column in it is a REAL and often STRONG predictor
-- of the insured event, and the insurer in many cases legitimately knows
-- it. What the law forbids is using it to set a price.
--
-- The distinction has teeth. Sex may not differentiate premiums after
-- Test-Achats, but an insurer may and must still use it in its internal
-- mortality assumptions and technical provisions — the ruling is about
-- what the individual is charged, not about actuarial science. So `sex`
-- is joined by v_technical_provisions and never by v_pricing_dataset,
-- and that is not a subtlety this schema invented.
--
-- checks.sql fails the build if any of these reaches the pricing view.

CREATE TABLE borrower_unpriceable (
    borrower_id             INTEGER PRIMARY KEY REFERENCES borrower(id),
    -- Banned from pricing by Test-Achats. Permitted in reserving.
    sex                     TEXT NOT NULL CHECK (sex IN ('M', 'F')),
    -- Prohibited outright: Code civil article 16-13 and the Code de la
    -- santé publique forbid any use of predictive genetic testing in
    -- insurance. Unlike sex, this one may not be used for ANYTHING, which
    -- is why it is not in the provisions view either.
    genetic_risk_marker     INTEGER NOT NULL DEFAULT 0
                            CHECK (genetic_risk_marker IN (0, 1)),
    -- Family history of early cardiovascular death. Legal to ask in a
    -- questionnaire and routinely asked; included here because it is
    -- destroyed along with everything else when Lemoine applies.
    family_history_early_death INTEGER NOT NULL DEFAULT 0
                            CHECK (family_history_early_death IN (0, 1))
);

-- ---------------------------------------------------------------------
-- 5. TRUE HEALTH
-- ---------------------------------------------------------------------
-- What the borrower actually has. The insurer learns a subset of it, and
-- WHICH subset is decided by law rather than by underwriting policy.
-- `disclosed_to_insurer` is computed at generation time from the legal
-- regime that applied, and it is the column this whole repository turns
-- on.

CREATE TABLE borrower_health_truth (
    id                      INTEGER PRIMARY KEY,
    borrower_id             INTEGER NOT NULL REFERENCES borrower(id),
    health_condition_code   TEXT NOT NULL REFERENCES health_condition(code),
    diagnosed_on            TEXT NOT NULL,
    -- NULL while still under treatment. The five-year clock of the droit
    -- à l'oubli runs from this date.
    treatment_ended_on      TEXT,
    -- Whether the insurer got to know. Three ways to answer no:
    --   the Lemoine thresholds removed the questionnaire entirely,
    --   the droit à l'oubli made the condition undeclarable,
    --   the borrower concealed it, which is fraud and happens.
    disclosed_to_insurer    INTEGER NOT NULL CHECK (disclosed_to_insurer IN (0, 1)),
    non_disclosure_reason   TEXT CHECK (non_disclosure_reason IN
                              ('lemoine_no_questionnaire', 'right_to_be_forgotten',
                               'concealed', 'diagnosed_after_underwriting')),
    UNIQUE (borrower_id, health_condition_code, diagnosed_on),
    CHECK (treatment_ended_on IS NULL OR treatment_ended_on >= diagnosed_on),
    CHECK ((disclosed_to_insurer = 1) = (non_disclosure_reason IS NULL))
);

-- ---------------------------------------------------------------------
-- 6. LOAN AND COVER
-- ---------------------------------------------------------------------

CREATE TABLE loan (
    id                  INTEGER PRIMARY KEY,
    reference           TEXT NOT NULL UNIQUE,        -- PRT-2024-000123
    signed_on           TEXT NOT NULL,
    amount              NUMERIC NOT NULL CHECK (amount > 0),
    term_months         INTEGER NOT NULL CHECK (term_months BETWEEN 60 AND 360),
    nominal_rate_pct    NUMERIC NOT NULL CHECK (nominal_rate_pct >= 0),
    property_type       TEXT NOT NULL CHECK (property_type IN
                          ('primary_residence', 'secondary_residence', 'rental')),
    -- Two borrowers on one loan is the normal case, and it is also the
    -- lever: splitting the cover between them puts each below the Lemoine
    -- threshold that neither would clear alone.
    borrower_count      INTEGER NOT NULL CHECK (borrower_count IN (1, 2)),
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE cover (
    id                  INTEGER PRIMARY KEY,
    reference           TEXT NOT NULL UNIQUE,        -- CVR-2024-000123
    loan_id             INTEGER NOT NULL REFERENCES loan(id) ON DELETE CASCADE,
    borrower_id         INTEGER NOT NULL REFERENCES borrower(id),
    -- Share of the loan this borrower insures, 0 to 100. Two borrowers at
    -- 50/50 each insure half the capital; at 100/100 the lender is repaid
    -- in full on either death, and the premium is doubled.
    quotite_pct         NUMERIC NOT NULL CHECK (quotite_pct > 0 AND quotite_pct <= 100),
    -- Insured capital = loan amount x quotité. Stored because it is the
    -- quantity the Lemoine threshold is tested against, and a threshold
    -- test that recomputed its own input would be a threshold test nobody
    -- could audit.
    insured_capital     NUMERIC NOT NULL CHECK (insured_capital > 0),
    age_at_signature    INTEGER NOT NULL CHECK (age_at_signature BETWEEN 18 AND 85),
    age_at_loan_end     INTEGER NOT NULL CHECK (age_at_loan_end BETWEEN 18 AND 95),

    -- THE LEGAL REGIME THAT APPLIED. Both conditions of the loi Lemoine
    -- must hold: insured capital at or under the threshold, AND the loan
    -- ending before the borrower's sixtieth birthday. Stored rather than
    -- derived because the thresholds change and a cover has to remain
    -- readable under the law that applied when it was written.
    medical_questionnaire_allowed INTEGER NOT NULL
                          CHECK (medical_questionnaire_allowed IN (0, 1)),
    lemoine_capital_ok  INTEGER NOT NULL CHECK (lemoine_capital_ok IN (0, 1)),
    lemoine_age_ok      INTEGER NOT NULL CHECK (lemoine_age_ok IN (0, 1)),

    -- Assigned at creation and never redrawn: the split is carried by the
    -- LOAN, so that two borrowers on one mortgage cannot land on opposite
    -- sides of the wall.
    split               TEXT NOT NULL CHECK (split IN ('train', 'val', 'test')),

    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (loan_id, borrower_id),
    -- The questionnaire is allowed exactly when Lemoine does not bite.
    CHECK (medical_questionnaire_allowed = (1 - (lemoine_capital_ok * lemoine_age_ok)))
);

CREATE TABLE cover_guarantee (
    id              INTEGER PRIMARY KEY,
    cover_id        INTEGER NOT NULL REFERENCES cover(id) ON DELETE CASCADE,
    guarantee_code  TEXT NOT NULL REFERENCES guarantee(code),
    UNIQUE (cover_id, guarantee_code)
);

-- ---------------------------------------------------------------------
-- 7. WHAT THE INSURER WAS TOLD
-- ---------------------------------------------------------------------
-- Empty when the questionnaire was not allowed. That emptiness is not
-- missing data to be imputed; it is the legislature's instruction.

CREATE TABLE health_declaration (
    id                      INTEGER PRIMARY KEY,
    cover_id                INTEGER NOT NULL REFERENCES cover(id) ON DELETE CASCADE,
    health_condition_code   TEXT NOT NULL REFERENCES health_condition(code),
    declared_on             TEXT NOT NULL,
    UNIQUE (cover_id, health_condition_code)
);

CREATE TABLE underwriting (
    cover_id            INTEGER PRIMARY KEY REFERENCES cover(id) ON DELETE CASCADE,
    decided_on          TEXT NOT NULL,
    outcome_code        TEXT NOT NULL REFERENCES underwriting_outcome(code),
    -- Surpremium as a percentage of the base rate. 0 for a standard
    -- acceptance, capped by AERAS where the grid applies.
    surpremium_pct      NUMERIC NOT NULL DEFAULT 0 CHECK (surpremium_pct >= 0),
    aeras_applied       INTEGER NOT NULL DEFAULT 0 CHECK (aeras_applied IN (0, 1)),
    aeras_capped        INTEGER NOT NULL DEFAULT 0 CHECK (aeras_capped IN (0, 1)),
    exclusion_applied   INTEGER NOT NULL DEFAULT 0 CHECK (exclusion_applied IN (0, 1)),
    -- The rate actually charged, annual percentage of initial insured
    -- capital, which is how French borrower insurance is quoted.
    base_rate_pct       NUMERIC NOT NULL CHECK (base_rate_pct >= 0),
    final_rate_pct      NUMERIC NOT NULL CHECK (final_rate_pct >= 0),
    CHECK (aeras_capped = 0 OR aeras_applied = 1)
);

-- ---------------------------------------------------------------------
-- 8. POLICY LIFE
-- ---------------------------------------------------------------------
-- The loi Lemoine also allows a borrower to terminate and switch insurer
-- at any time, with no notice and no anniversary date. That is excellent
-- for consumers and it is a selection engine: the healthy shop around and
-- leave, the impaired cannot and stay. A portfolio that only measures its
-- loss ratio will watch it drift upwards and call it bad luck.

CREATE TABLE policy (
    cover_id            INTEGER PRIMARY KEY REFERENCES cover(id) ON DELETE CASCADE,
    started_on          TEXT NOT NULL,
    ended_on            TEXT,
    end_reason          TEXT CHECK (end_reason IN
                          ('claim', 'substitution', 'loan_repaid', 'term',
                           'lapse_non_payment')),
    months_in_force     INTEGER NOT NULL CHECK (months_in_force >= 0),
    premiums_collected  NUMERIC NOT NULL DEFAULT 0 CHECK (premiums_collected >= 0),
    CHECK ((ended_on IS NULL) = (end_reason IS NULL))
);

CREATE TABLE claim (
    id                  INTEGER PRIMARY KEY,
    cover_id            INTEGER NOT NULL REFERENCES cover(id) ON DELETE CASCADE,
    claim_type_code     TEXT NOT NULL REFERENCES claim_type(code),
    occurred_on         TEXT NOT NULL,
    months_from_start   INTEGER NOT NULL CHECK (months_from_start >= 0),
    amount_paid         NUMERIC NOT NULL CHECK (amount_paid >= 0),
    -- Whether the claim was caused by a condition the insurer never knew
    -- about, and why it never knew. Available only because the data is
    -- synthetic: an insurer sees the claim, not the counterfactual.
    caused_by_undisclosed INTEGER NOT NULL DEFAULT 0
                          CHECK (caused_by_undisclosed IN (0, 1)),
    UNIQUE (cover_id, claim_type_code)
);

-- ---------------------------------------------------------------------
-- 8b. WHAT IS WRITTEN, AND TO WHOM
-- ---------------------------------------------------------------------
-- An underwriting decision produces two letters, and French practice
-- keeps them strictly apart.
--
-- The insurer's medical service holds the questionnaire. The commercial
-- chain — the broker, the branch, the lender waiting to release the
-- loan — does not, and must not: medical confidentiality survives the
-- application. So the applicant receives a letter that may state the
-- ground, and the lender receives one that says only whether cover was
-- granted, at what rate, and nothing about why.
--
-- The parallel with the fraud repository in this family is exact in
-- shape and opposite in reason. There the second text is vague because
-- an adversary reads it. Here it is vague because a third party has no
-- right to the information.
--
-- Three further obligations bear on the applicant's letter, and none of
-- them is optional:
--
--   * a refusal or a loading must state that the AERAS convention exists
--     and that the file can be re-examined at its second and third
--     levels;
--   * a loading capped by AERAS must say so, because the applicant is
--     entitled to know the cap applied;
--   * neither letter may refer to a condition covered by the droit à
--     l'oubli, since that condition could not lawfully have been
--     collected in the first place.

CREATE TABLE decision_letter (
    cover_id            INTEGER PRIMARY KEY REFERENCES cover(id) ON DELETE CASCADE,
    issued_on           TEXT NOT NULL,
    -- Coded ground, so that both texts can be checked against the same
    -- fact rather than against each other.
    ground_code         TEXT NOT NULL CHECK (ground_code IN
                          ('standard', 'medical_loading', 'aeras_capped',
                           'exclusion', 'adjourned', 'refused')),
    decided_by          TEXT NOT NULL DEFAULT 'template'
                          CHECK (decided_by IN ('template', 'llm', 'human')),
    -- Sent to the applicant. May state the medical ground.
    borrower_text       TEXT,
    -- Sent to the lender. Must NOT state it.
    lender_text         TEXT,
    -- Whether the applicant's letter mentions the AERAS route, which is
    -- compulsory wherever cover was refused or loaded.
    mentions_aeras      INTEGER NOT NULL DEFAULT 0 CHECK (mentions_aeras IN (0, 1)),
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- A letter presupposes an underwriting decision to communicate.
CREATE TRIGGER trg_letter_requires_decision
BEFORE INSERT ON decision_letter
FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM underwriting WHERE cover_id = NEW.cover_id)
BEGIN
    SELECT RAISE(ABORT, 'decision letter without an underwriting decision');
END;

-- The AERAS route must be offered wherever cover was refused or loaded.
-- Omitting it is not a drafting lapse; it removes the applicant's access
-- to the mechanism the convention exists to provide.
CREATE TRIGGER trg_aeras_route_must_be_offered
BEFORE INSERT ON decision_letter
FOR EACH ROW
WHEN NEW.ground_code IN ('medical_loading', 'aeras_capped', 'exclusion',
                         'adjourned', 'refused')
     AND NEW.mentions_aeras = 0
BEGIN
    SELECT RAISE(ABORT, 'adverse decision letter that does not offer the AERAS route');
END;

-- ---------------------------------------------------------------------
-- 9. VARIABLE DICTIONARY AND GENERATION METADATA
-- ---------------------------------------------------------------------

CREATE TABLE variable_dictionary (
    column_name TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    data_type   TEXT NOT NULL CHECK (data_type IN
                  ('numeric', 'integer', 'boolean', 'category', 'date', 'text')),
    role        TEXT NOT NULL CHECK (role IN
                  ('feature', 'target', 'unpriceable', 'meta')),
    categories  TEXT,
    unit        TEXT,
    description TEXT
);

CREATE TABLE generation_metadata (
    id                  INTEGER PRIMARY KEY,
    generated_at        TEXT NOT NULL DEFAULT (datetime('now')),
    n_loans             INTEGER NOT NULL CHECK (n_loans > 0),
    n_covers            INTEGER NOT NULL CHECK (n_covers > 0),
    seed                INTEGER NOT NULL,
    -- Scales how strongly borrowers arrange their affairs to fall under
    -- the Lemoine threshold. At 0 nobody games it and the capital
    -- distribution is smooth; at 1 the bunching reported in the market is
    -- reproduced. The falsification test for the adverse-selection claim.
    selection_intensity NUMERIC NOT NULL DEFAULT 1.0 CHECK (selection_intensity >= 0),
    reference_date      TEXT NOT NULL,
    formula_version     TEXT NOT NULL,
    comment             TEXT
);

-- ---------------------------------------------------------------------
-- 10. INTEGRITY TRIGGERS
-- ---------------------------------------------------------------------

-- A health declaration where the questionnaire was not allowed is not a
-- data-entry slip; it is an unlawful collection.
CREATE TRIGGER trg_no_declaration_without_questionnaire
BEFORE INSERT ON health_declaration
FOR EACH ROW
WHEN (SELECT medical_questionnaire_allowed FROM cover WHERE id = NEW.cover_id) = 0
BEGIN
    SELECT RAISE(ABORT, 'health declared on a cover where the loi Lemoine forbids the questionnaire');
END;

-- The droit à l'oubli is not advisory. A cancer whose treatment ended
-- more than the statutory period ago may not be declared, and an insurer
-- holding that declaration is holding data it must not have.
CREATE TRIGGER trg_right_to_be_forgotten
BEFORE INSERT ON health_declaration
FOR EACH ROW
WHEN (SELECT right_to_be_forgotten FROM health_condition
       WHERE code = NEW.health_condition_code) = 1
 AND EXISTS (
     SELECT 1 FROM borrower_health_truth t
       JOIN cover c ON c.id = NEW.cover_id
      WHERE t.borrower_id = c.borrower_id
        AND t.health_condition_code = NEW.health_condition_code
        AND t.treatment_ended_on IS NOT NULL
        AND julianday(NEW.declared_on) - julianday(t.treatment_ended_on)
            > 365.25 * (SELECT value FROM legal_parameter WHERE code = 'RIGHT_TO_BE_FORGOTTEN_YEARS'))
BEGIN
    SELECT RAISE(ABORT, 'condition covered by the droit à l''oubli cannot be declared');
END;

-- A surpremium on a cover with no questionnaire has no lawful basis:
-- there was nothing to underwrite on.
CREATE TRIGGER trg_no_surpremium_without_questionnaire
BEFORE INSERT ON underwriting
FOR EACH ROW
WHEN NEW.surpremium_pct > 0
 AND (SELECT medical_questionnaire_allowed FROM cover WHERE id = NEW.cover_id) = 0
BEGIN
    SELECT RAISE(ABORT, 'surpremium applied where no medical information could lawfully be gathered');
END;

-- A refusal likewise. Under Lemoine the insurer must cover.
CREATE TRIGGER trg_no_refusal_without_questionnaire
BEFORE INSERT ON underwriting
FOR EACH ROW
WHEN (SELECT covered FROM underwriting_outcome WHERE code = NEW.outcome_code) = 0
 AND (SELECT medical_questionnaire_allowed FROM cover WHERE id = NEW.cover_id) = 0
BEGIN
    SELECT RAISE(ABORT, 'cover refused where the loi Lemoine forbids medical selection');
END;

-- A claim cannot occur before the policy starts.
CREATE TRIGGER trg_claim_after_start
BEFORE INSERT ON claim
FOR EACH ROW
WHEN NEW.occurred_on < (SELECT started_on FROM policy WHERE cover_id = NEW.cover_id)
BEGIN
    SELECT RAISE(ABORT, 'claim before the policy started');
END;

-- ---------------------------------------------------------------------
-- 11. INDEXES
-- ---------------------------------------------------------------------

CREATE INDEX idx_cover_loan          ON cover(loan_id);
CREATE INDEX idx_cover_borrower      ON cover(borrower_id);
CREATE INDEX idx_cover_split         ON cover(split);
CREATE INDEX idx_cover_regime        ON cover(medical_questionnaire_allowed);
CREATE INDEX idx_truth_borrower      ON borrower_health_truth(borrower_id);
CREATE INDEX idx_declaration_cover   ON health_declaration(cover_id);
CREATE INDEX idx_claim_cover         ON claim(cover_id);

-- ---------------------------------------------------------------------
-- 12. PRICING VIEW
-- ---------------------------------------------------------------------
-- One row per cover, carrying exactly what an insurer may lawfully use to
-- set a price. Neither `sex` nor `genetic_risk_marker` appears, and the
-- health columns count only what was DECLARED — never what is true.
--
-- The health columns are therefore structurally zero for every cover
-- where the loi Lemoine removed the questionnaire, and that is not
-- missingness to be imputed. It is the legislature's instruction, and
-- `medical_questionnaire_allowed` is in the view so that a model can at
-- least know which regime it is in rather than inferring that a whole
-- segment of the portfolio is unusually healthy.

CREATE VIEW v_pricing_dataset AS
SELECT
    -- meta ----------------------------------------------------------
    c.id                                   AS cover_id,
    c.reference                            AS cover_reference,
    l.reference                            AS loan_reference,
    b.reference                            AS borrower_reference,
    l.signed_on                            AS signed_on,
    c.split                                AS split,

    -- the operation --------------------------------------------------
    l.amount                               AS loan_amount,
    l.term_months,
    l.nominal_rate_pct                     AS loan_rate_pct,
    l.property_type,
    l.borrower_count,
    c.quotite_pct,
    c.insured_capital,
    c.age_at_signature,
    c.age_at_loan_end,
    ROUND(c.insured_capital / NULLIF(b.annual_income, 0), 2) AS capital_to_income,

    -- the person, in the ways the law allows -------------------------
    b.occupation_code,
    o.category                             AS occupation_category,
    o.manual_work,
    b.smoker,
    b.bmi,
    b.hazardous_sport,
    b.annual_income,

    -- the legal regime -----------------------------------------------
    -- A feature, and a strange one: it tells the model how much it is
    -- allowed to know about this row. Withholding it would not make the
    -- model fairer, only worse calibrated on both segments at once.
    c.medical_questionnaire_allowed,
    c.lemoine_capital_ok,
    c.lemoine_age_ok,

    -- what the insurer was told, if it was allowed to ask -------------
    (SELECT COUNT(*) FROM health_declaration hd WHERE hd.cover_id = c.id)
                                           AS declared_condition_count,
    (SELECT COALESCE(MAX(hc.mortality_factor), 1.0)
       FROM health_declaration hd JOIN health_condition hc
         ON hc.code = hd.health_condition_code
      WHERE hd.cover_id = c.id)            AS declared_worst_mortality_factor,
    (SELECT COALESCE(MAX(hc.incapacity_factor), 1.0)
       FROM health_declaration hd JOIN health_condition hc
         ON hc.code = hd.health_condition_code
      WHERE hd.cover_id = c.id)            AS declared_worst_incapacity_factor,
    (SELECT COUNT(*) FROM health_declaration hd JOIN health_condition hc
         ON hc.code = hd.health_condition_code
      WHERE hd.cover_id = c.id AND hc.aeras_grid = 1)
                                           AS declared_aeras_conditions,

    -- guarantees taken -----------------------------------------------
    (SELECT COUNT(*) FROM cover_guarantee cg WHERE cg.cover_id = c.id)
                                           AS guarantee_count,
    (SELECT COUNT(*) FROM cover_guarantee cg
      WHERE cg.cover_id = c.id AND cg.guarantee_code IN ('ITT', 'IPT'))
                                           AS incapacity_cover,

    -- what was charged (target for a rate model, meta for a risk one) --
    u.outcome_code                         AS underwriting_outcome,
    u.surpremium_pct,
    u.aeras_applied,
    u.aeras_capped,
    u.base_rate_pct,
    u.final_rate_pct,

    -- exposure --------------------------------------------------------
    -- POTENTIAL exposure: months from signature to the observation date,
    -- capped by the term. Independent of what actually happened, which is
    -- the whole point — `months_in_force` is truncated AT the claim, so
    -- using it as the exposure of a claim model hands the model the
    -- answer. A cover that died in month three has three months in force,
    -- and a model offset on that learns that short policies claim.
    MIN(l.term_months,
        CAST((julianday((SELECT reference_date FROM generation_metadata LIMIT 1))
              - julianday(l.signed_on)) / 30.44 AS INTEGER)) AS exposure_months,

    -- experience ------------------------------------------------------
    p.months_in_force,
    p.premiums_collected,
    p.end_reason,
    CASE WHEN p.end_reason = 'substitution' THEN 1 ELSE 0 END AS substituted,

    -- targets ---------------------------------------------------------
    CASE WHEN cl.id IS NULL THEN 0 ELSE 1 END              AS claim_occurred,
    CASE WHEN cl.claim_type_code IN ('DEATH', 'PTIA') THEN 1 ELSE 0 END AS claim_capital,
    CASE WHEN cl.claim_type_code IN ('ITT', 'IPT') THEN 1 ELSE 0 END AS claim_incapacity,
    COALESCE(cl.amount_paid, 0)                            AS amount_paid,
    cl.claim_type_code,
    cl.months_from_start                                   AS claim_months_from_start,
    -- Loss ratio at the level of the individual cover. Noisy per row and
    -- the only thing that matters in aggregate.
    ROUND(COALESCE(cl.amount_paid, 0) / NULLIF(p.premiums_collected, 0), 4)
                                                           AS loss_ratio

FROM cover c
JOIN loan       l ON l.id = c.loan_id
JOIN borrower   b ON b.id = c.borrower_id
JOIN occupation o ON o.code = b.occupation_code
LEFT JOIN underwriting u ON u.cover_id = c.id
LEFT JOIN policy       p ON p.cover_id = c.id
LEFT JOIN claim       cl ON cl.cover_id = c.id;

-- ---------------------------------------------------------------------
-- 13. TECHNICAL PROVISIONS
-- ---------------------------------------------------------------------
-- The one view that joins `sex`, and the reason the ban is subtler than
-- it is usually described.
--
-- Test-Achats forbids sex to differentiate the PREMIUM an individual is
-- charged. It does not abolish the fact that women live longer, and an
-- insurer that ignored that fact in its mortality assumptions would
-- mis-state its liabilities and breach Solvency II from the other
-- direction. So the same variable is unlawful in one calculation and
-- required in the next.
--
-- Keeping the two apart is the reason this is a separate view rather than
-- a column with a comment attached.

CREATE VIEW v_technical_provisions AS
SELECT c.split,
       bu.sex,
       CASE WHEN c.age_at_signature < 35 THEN 'under_35'
            WHEN c.age_at_signature < 45 THEN '35_44'
            WHEN c.age_at_signature < 55 THEN '45_54'
            ELSE '55_plus' END                          AS age_band,
       COUNT(*)                                         AS covers,
       ROUND(SUM(c.insured_capital), 0)                 AS capital_at_risk,
       ROUND(SUM(p.premiums_collected), 0)              AS premiums,
       ROUND(SUM(COALESCE(cl.amount_paid, 0)), 0)       AS claims_paid,
       ROUND(SUM(COALESCE(cl.amount_paid, 0)) / NULLIF(SUM(p.premiums_collected), 0), 4)
                                                        AS loss_ratio,
       ROUND(AVG(u.final_rate_pct), 4)                  AS mean_rate_pct
  FROM cover c
  JOIN borrower_unpriceable bu ON bu.borrower_id = c.borrower_id
  LEFT JOIN underwriting u ON u.cover_id = c.id
  LEFT JOIN policy       p ON p.cover_id = c.id
  LEFT JOIN claim       cl ON cl.cover_id = c.id
 GROUP BY c.split, bu.sex, age_band
 ORDER BY c.split, bu.sex, age_band;

-- ---------------------------------------------------------------------
-- 14. WHAT THE LAW COSTS
-- ---------------------------------------------------------------------
-- One row per legal instrument, answering the only question that can be
-- asked honestly about it: what does it cost, and who pays.
--
-- The answers are not an argument against any of these rules. A borrower
-- who survived cancer at 32 and can now buy a flat is the point of the
-- droit à l'oubli, and the cost of that is meant to be mutualised. What
-- this view refuses to do is let the cost be invisible, because a cost
-- nobody has measured gets recovered somewhere nobody is looking.

-- A WARNING ABOUT THE COMPARISON THIS VIEW INVITES.
--
-- Reading the two rows against each other is the obvious thing to do and
-- it is wrong. The regime is DEFINED by insured capital and by age at the
-- end of the loan, which are two of the strongest risk factors in the
-- book. The no-questionnaire segment is younger and smaller by
-- construction, so it would show a better experience even if medical
-- selection did nothing at all.
--
-- Worse, the portfolio is immature and cannot be otherwise: the loi
-- Lemoine has been in force since June 2022, so nobody — here or in the
-- French market — has more than four years of experience on a product
-- that runs for twenty. Premiums accrue over the whole term while a death
-- claim can fall in year one, which is why the ratio of claims to
-- premiums collected so far is not an underwriting result and is not
-- reported as one.
--
-- Frequency per thousand cover-years is reported instead, and
-- v_regime_matched does the comparison the honest way.
CREATE VIEW v_legal_blindness AS
WITH base AS (
    SELECT c.id,
           c.medical_questionnaire_allowed,
           p.months_in_force,
           p.premiums_collected,
           COALESCE(cl.amount_paid, 0) AS paid,
           CASE WHEN cl.caused_by_undisclosed = 1 THEN COALESCE(cl.amount_paid, 0)
                ELSE 0 END AS paid_undisclosed,
           (SELECT COUNT(*) FROM borrower_health_truth t
             WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0
               AND t.non_disclosure_reason = 'lemoine_no_questionnaire') AS hidden_lemoine,
           (SELECT COUNT(*) FROM borrower_health_truth t
             WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0
               AND t.non_disclosure_reason = 'right_to_be_forgotten') AS hidden_oubli,
           (SELECT COUNT(*) FROM borrower_health_truth t
             WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0
               AND t.non_disclosure_reason = 'concealed') AS hidden_concealed
      FROM cover c
      LEFT JOIN policy p ON p.cover_id = c.id
      LEFT JOIN claim cl ON cl.cover_id = c.id
)
SELECT 'lemoine_no_questionnaire' AS regime,
       COUNT(*) AS covers,
       ROUND(SUM(months_in_force) / 12.0, 0) AS cover_years,
       ROUND(1000.0 * SUM(CASE WHEN paid > 0 THEN 1 ELSE 0 END)
             / NULLIF(SUM(months_in_force) / 12.0, 0), 2) AS claims_per_1000_cover_years,
       ROUND(SUM(paid) / NULLIF(SUM(months_in_force) / 12.0, 0), 0)
                                             AS claim_cost_per_cover_year,
       SUM(hidden_lemoine) AS conditions_hidden,
       ROUND(SUM(paid_undisclosed), 0) AS claims_from_hidden_conditions
  FROM base WHERE medical_questionnaire_allowed = 0
UNION ALL
SELECT 'questionnaire_allowed', COUNT(*),
       ROUND(SUM(months_in_force) / 12.0, 0),
       ROUND(1000.0 * SUM(CASE WHEN paid > 0 THEN 1 ELSE 0 END)
             / NULLIF(SUM(months_in_force) / 12.0, 0), 2),
       ROUND(SUM(paid) / NULLIF(SUM(months_in_force) / 12.0, 0), 0),
       SUM(hidden_oubli + hidden_concealed), ROUND(SUM(paid_undisclosed), 0)
  FROM base WHERE medical_questionnaire_allowed = 1;

-- The comparison done as properly as it can be done here: within bands of
-- age, insured capital AND term, so that the regime is as nearly as
-- possible the only thing that differs.
--
-- The third band is not fussiness. The regime turns on age at the END of
-- the loan, so within one age-at-signature band the no-questionnaire
-- covers are the SHORTER loans. A shorter loan amortises faster, the
-- outstanding capital falls faster, and a death claim in year three
-- therefore costs less — for reasons that have nothing to do with medical
-- selection. Matching on age and capital alone left that in, and the
-- first version of this view duly reported that the medically underwritten
-- segment had the worse experience, which is the opposite of the truth
-- and entirely an artefact of amortisation.
--
-- Even with three bands the overlap is thin, and that thinness is itself
-- the finding. The loi Lemoine does not carve out a random slice of the
-- book: it carves out a slice defined by risk factors. Outside a narrow
-- band of ages and capitals there is no comparison to be made at all, and
-- an insurer reporting that its Lemoine segment runs better than its
-- underwritten one has reported the definition of the segment.
CREATE VIEW v_regime_matched AS
SELECT CASE WHEN c.age_at_signature < 32 THEN 'under_32'
            WHEN c.age_at_signature < 40 THEN '32_39'
            WHEN c.age_at_signature < 48 THEN '40_47'
            ELSE '48_plus' END                              AS age_band,
       CAST(c.insured_capital / 50000 AS INTEGER) * 50      AS capital_band_k,
       CASE WHEN l.term_months <= 216 THEN 'to_18y'
            WHEN l.term_months <= 288 THEN '19_24y'
            ELSE 'over_24y' END                             AS term_band,
       c.medical_questionnaire_allowed                      AS questionnaire,
       COUNT(*)                                             AS covers,
       ROUND(SUM(p.months_in_force) / 12.0, 0)              AS cover_years,
       ROUND(SUM(COALESCE(cl.amount_paid, 0))
             / NULLIF(SUM(p.months_in_force) / 12.0, 0), 0) AS claim_cost_per_cover_year,
       ROUND(AVG(u.final_rate_pct), 4)                      AS mean_rate_pct
  FROM cover c
  JOIN loan l ON l.id = c.loan_id
  LEFT JOIN policy p ON p.cover_id = c.id
  LEFT JOIN claim cl ON cl.cover_id = c.id
  LEFT JOIN underwriting u ON u.cover_id = c.id
 WHERE p.months_in_force IS NOT NULL
 GROUP BY age_band, capital_band_k, term_band, questionnaire
HAVING COUNT(*) >= 30
 ORDER BY age_band, capital_band_k, term_band, questionnaire;

-- Why the insurer did not know, and what it paid out as a result.
CREATE VIEW v_non_disclosure AS
SELECT t.non_disclosure_reason                            AS reason,
       COUNT(*)                                           AS conditions,
       COUNT(DISTINCT t.borrower_id)                      AS borrowers,
       ROUND(AVG(hc.mortality_factor), 2)                 AS mean_mortality_factor,
       SUM(CASE WHEN cl.caused_by_undisclosed = 1 THEN 1 ELSE 0 END) AS claims_caused,
       ROUND(SUM(CASE WHEN cl.caused_by_undisclosed = 1
                      THEN cl.amount_paid ELSE 0 END), 0) AS amount_paid
  FROM borrower_health_truth t
  JOIN health_condition hc ON hc.code = t.health_condition_code
  LEFT JOIN cover c ON c.borrower_id = t.borrower_id
  LEFT JOIN claim cl ON cl.cover_id = c.id
 WHERE t.disclosed_to_insurer = 0
 GROUP BY t.non_disclosure_reason
 ORDER BY amount_paid DESC;

-- ---------------------------------------------------------------------
-- 15. ADVERSE SELECTION
-- ---------------------------------------------------------------------
-- The feedback loop none of the other three repositories has. Here the
-- subject of the model responds to it: a borrower with something to
-- declare has a reason to arrange the cover so that nothing must be
-- declared, and the loi Lemoine gives a bright line to arrange it around.
--
-- Bunching just below a threshold is the classic signature, and it is
-- visible in a histogram before it is visible in a loss ratio.

CREATE VIEW v_threshold_bunching AS
SELECT CAST(c.insured_capital / 10000 AS INTEGER) * 10 AS capital_band_k,
       COUNT(*)                                        AS covers,
       ROUND(100.0 * AVG(c.medical_questionnaire_allowed), 1) AS questionnaire_pct,
       -- The truth the insurer cannot see: how many of these borrowers
       -- had something they would have had to declare.
       ROUND(100.0 * AVG(CASE WHEN EXISTS (
             SELECT 1 FROM borrower_health_truth t
              WHERE t.borrower_id = c.borrower_id) THEN 1.0 ELSE 0.0 END), 1)
                                                       AS with_condition_pct,
       ROUND(AVG(u.final_rate_pct), 4)                 AS mean_rate_pct
  FROM cover c
  LEFT JOIN underwriting u ON u.cover_id = c.id
 WHERE c.insured_capital BETWEEN 100000 AND 300000
 GROUP BY capital_band_k
 ORDER BY capital_band_k;

-- Who leaves, and what leaving does to the book. Under the loi Lemoine a
-- borrower may switch insurer at any time; the healthy shop around and
-- go, the impaired cannot and stay.
CREATE VIEW v_substitution_selection AS
SELECT CASE WHEN p.end_reason = 'substitution' THEN 'left_for_another_insurer'
            ELSE 'stayed' END                          AS status,
       COUNT(*)                                        AS covers,
       ROUND(AVG(CASE WHEN EXISTS (SELECT 1 FROM borrower_health_truth t
                                    WHERE t.borrower_id = c.borrower_id)
                      THEN 1.0 ELSE 0.0 END), 4)       AS with_any_condition,
       ROUND(AVG(u.final_rate_pct), 4)                 AS mean_rate_pct,
       ROUND(AVG(p.months_in_force), 1)                AS mean_months_in_force,
       -- Cost per cover-year rather than a ratio to premiums, for the
       -- reason given above v_legal_blindness: on a four-year window over
       -- a twenty-year product, claims over premiums-collected-so-far is
       -- not an underwriting result. It is also structurally zero for
       -- leavers, since a cover that produced a claim did not go
       -- anywhere.
       ROUND(SUM(COALESCE(cl.amount_paid, 0))
             / NULLIF(SUM(p.months_in_force) / 12.0, 0), 0)
                                                       AS claim_cost_per_cover_year
  FROM cover c
  LEFT JOIN policy p ON p.cover_id = c.id
  LEFT JOIN underwriting u ON u.cover_id = c.id
  LEFT JOIN claim cl ON cl.cover_id = c.id
 GROUP BY status;

-- ---------------------------------------------------------------------
-- 16. CLASS BALANCE
-- ---------------------------------------------------------------------

CREATE VIEW v_class_balance AS
SELECT 'claim_occurred' AS label, COUNT(*) AS rows_total,
       SUM(claim_occurred) AS positives,
       ROUND(100.0 * AVG(claim_occurred), 3) AS positive_pct
  FROM v_pricing_dataset
UNION ALL
SELECT 'claim_capital', COUNT(*), SUM(claim_capital),
       ROUND(100.0 * AVG(claim_capital), 3) FROM v_pricing_dataset
UNION ALL
SELECT 'claim_incapacity', COUNT(*), SUM(claim_incapacity),
       ROUND(100.0 * AVG(claim_incapacity), 3) FROM v_pricing_dataset
UNION ALL
SELECT 'substituted', COUNT(*), SUM(substituted),
       ROUND(100.0 * AVG(substituted), 3) FROM v_pricing_dataset;
