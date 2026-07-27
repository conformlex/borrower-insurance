"""Synthetic borrower-insurance portfolios, from application to claim.

Everything is drawn from one seed. As in the three sibling repositories,
the latent process is written down explicitly so that what a model can and
cannot recover is a property of the world rather than an accident.

WHAT THIS GENERATOR HAS THAT THE OTHERS DO NOT
----------------------------------------------
A subject who responds. In credit, recruitment and ward medicine the
person being scored does not act on the model. Here they do, twice:

  * A borrower with something to declare has a reason to arrange the
    cover so that nothing must be declared, and the loi Lemoine gives a
    bright line at 200,000 EUR to arrange it around. Two borrowers can
    split a 380,000 EUR loan 50/50 and neither is asked a single medical
    question.

  * The same law lets anyone terminate and switch insurer at any time.
    That is excellent for consumers and it is a selection engine: the
    healthy shop around and leave, the impaired cannot and stay.

Both are scaled by `selection_intensity`, which can be set to zero. At
zero nobody games anything, the capital distribution is smooth and the
loss ratios of the two regimes converge. That is the falsification test.

THE THREE ROUTES BY WHICH A TRUE PREDICTOR FAILS TO REACH THE PRICE
-------------------------------------------------------------------
  sex                   banned by Test-Achats. Known to the insurer,
                        lawful in reserving, unlawful in the premium.
  health, under Lemoine never collected. The questionnaire is forbidden.
  health, forgotten     collected in the past and now undeclarable.

Only the first resembles the other repositories. The other two are the
state destroying information on purpose, and the interesting question is
not whether that is right — it is where the cost lands.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

DATE_MIN = date(2022, 7, 1)      # the loi Lemoine applies from mid-2022
DATE_MAX = date(2026, 6, 30)
OBSERVATION_END = DATE_MAX

# --- occupations, and how sex sorts into them -------------------------
# Share of women in each trade, at roughly the French figures. This table
# is the single most important thing in the file: it is why a tariff that
# never sees `sex` still charges men and women differently, and why that
# cannot be fixed by dropping a column.
OCCUPATIONS = [
    # code,            weight, share_female, income_mean
    ("EXEC_MGMT",         6,   0.36,  68000),
    ("EXEC_ENG",          9,   0.28,  56000),
    ("TEACHER",           7,   0.71,  36000),
    ("NURSE",             6,   0.87,  33000),
    ("CIVIL_SERVANT",     9,   0.62,  32000),
    ("CLERICAL",         14,   0.76,  30000),
    ("RETAIL",            9,   0.68,  26000),
    ("DRIVER",            6,   0.11,  30000),
    ("CONSTRUCTION",      8,   0.09,  29000),
    ("FARM",              3,   0.29,  27000),
    ("CRAFTSMAN",         6,   0.22,  33000),
    ("SHOPKEEPER",        5,   0.44,  34000),
    ("LIBERAL",           4,   0.48,  62000),
    ("SECURITY",          4,   0.19,  31000),
]

# --- health -----------------------------------------------------------
# (code, base annual incidence per person at 40, age slope, share_female,
#  smoker multiplier, treatable — whether treatment ends and the
#  droit à l'oubli clock can start)
CONDITIONS = [
    ("BREAST_CANCER",   0.0016, 0.055, 0.98, 1.05, True),
    ("PROSTATE_CANCER", 0.0014, 0.085, 0.00, 1.00, True),
    ("COLON_CANCER",    0.0009, 0.075, 0.46, 1.25, True),
    ("MELANOMA",        0.0008, 0.040, 0.52, 1.00, True),
    ("LEUKAEMIA",       0.0004, 0.045, 0.44, 1.15, True),
    ("HEPATITIS_C",     0.0006, 0.010, 0.38, 1.10, True),
    ("HIV",             0.0004, 0.005, 0.30, 1.05, False),
    ("DIABETES_1",      0.0006, 0.005, 0.46, 1.00, False),
    ("DIABETES_2",      0.0090, 0.070, 0.44, 1.35, False),
    ("CORONARY",        0.0060, 0.090, 0.30, 2.10, False),
    ("HYPERTENSION",    0.0220, 0.075, 0.48, 1.25, False),
    ("STROKE_HISTORY",  0.0018, 0.085, 0.45, 1.70, False),
    ("ASTHMA_SEVERE",   0.0030, 0.010, 0.56, 1.20, False),
    ("COPD",            0.0025, 0.080, 0.42, 3.60, False),
    ("DEPRESSION",      0.0150, 0.010, 0.64, 1.30, True),
    ("BIPOLAR",         0.0012, 0.005, 0.52, 1.15, False),
    ("BACK_CHRONIC",    0.0180, 0.045, 0.53, 1.10, False),
    ("MS",              0.0007, 0.010, 0.70, 1.00, False),
]

CONDITION_FACTORS = {
    "BREAST_CANCER": (2.60, 2.10), "PROSTATE_CANCER": (2.10, 1.70),
    "COLON_CANCER": (3.10, 2.40), "MELANOMA": (2.30, 1.60),
    "LEUKAEMIA": (3.80, 3.10), "HEPATITIS_C": (1.75, 1.55),
    "HIV": (2.05, 1.80), "DIABETES_1": (2.20, 2.35), "DIABETES_2": (1.55, 1.70),
    "CORONARY": (2.90, 2.45), "HYPERTENSION": (1.28, 1.18),
    "STROKE_HISTORY": (3.20, 3.60), "ASTHMA_SEVERE": (1.35, 1.60),
    "COPD": (2.15, 2.30), "DEPRESSION": (1.42, 2.80), "BIPOLAR": (1.95, 3.40),
    "BACK_CHRONIC": (1.05, 2.60), "MS": (2.40, 4.20),
}
FORGETTABLE = {"BREAST_CANCER", "PROSTATE_CANCER", "COLON_CANCER", "MELANOMA",
               "LEUKAEMIA", "HEPATITIS_C"}
AERAS_GRID = {"BREAST_CANCER", "PROSTATE_CANCER", "COLON_CANCER", "MELANOMA",
              "LEUKAEMIA", "HEPATITIS_C", "HIV", "DIABETES_1", "DIABETES_2",
              "CORONARY", "STROKE_HISTORY", "COPD", "BIPOLAR", "MS"}

OCCUPATION_FACTORS = {
    "EXEC_MGMT": (0.82, 0.70), "EXEC_ENG": (0.85, 0.72), "TEACHER": (0.86, 0.88),
    "NURSE": (1.05, 1.42), "CIVIL_SERVANT": (0.95, 1.05), "CLERICAL": (1.00, 1.00),
    "RETAIL": (1.08, 1.12), "DRIVER": (1.46, 1.68), "CONSTRUCTION": (1.52, 1.95),
    "FARM": (1.38, 1.72), "CRAFTSMAN": (1.24, 1.55), "SHOPKEEPER": (1.12, 1.20),
    "LIBERAL": (0.88, 0.82), "SECURITY": (1.30, 1.48),
}


def _weighted(rng: random.Random, pairs) -> str:
    total = sum(w for _, w in pairs)
    draw = rng.random() * total
    upto = 0.0
    for value, weight in pairs:
        upto += weight
        if draw <= upto:
            return value
    return pairs[-1][0]


def _clamp(value, low, high):
    return max(low, min(high, value))


class Generator:
    """Builds every loan, cover, policy and claim from one seed."""

    def __init__(self, seed: int = 20260727, selection_intensity: float = 1.0,
                 lemoine_capital_threshold: float = 200000.0,
                 lemoine_age_at_end: int = 60,
                 right_to_be_forgotten_years: int = 5,
                 aeras_cap_pct: float = 100.0):
        # Legal parameters are PASSED IN, read from the database by the
        # caller, never hardcoded here. They are the numbers a legislature
        # moves, and a threshold that lives in the table and in the
        # generator is a threshold that will differ between them the first
        # time it changes.
        self.selection = float(selection_intensity)
        self.lemoine_capital = float(lemoine_capital_threshold)
        self.lemoine_age = int(lemoine_age_at_end)
        self.oubli_years = int(right_to_be_forgotten_years)
        self.aeras_cap = float(aeras_cap_pct)

        self.rng_person = random.Random(seed + 1)
        self.rng_health = random.Random(seed + 2)
        self.rng_loan = random.Random(seed + 3)
        self.rng_select = random.Random(seed + 4)
        self.rng_underwrite = random.Random(seed + 5)
        self.rng_claim = random.Random(seed + 6)
        self.rng_lapse = random.Random(seed + 7)
        self.rng_split = random.Random(seed + 8)

    # -- people --------------------------------------------------------

    def borrower(self, signed_on: date) -> dict:
        """One applicant.

        Sex is drawn FIRST and occupation conditional on it, which is the
        right causal order and the reason the ban is porous: the tariff
        never sees sex, but it sees a nurse.
        """
        rng = self.rng_person
        sex = "F" if rng.random() < 0.505 else "M"

        # Occupation, conditional on sex. Reweighting each trade by its
        # share of women is what turns the ban into a leak.
        weights = [(code, weight * (share if sex == "F" else 1 - share))
                   for code, weight, share, _income in OCCUPATIONS]
        occupation = _weighted(rng, weights)
        income_mean = next(i for c, _w, _s, i in OCCUPATIONS if c == occupation)

        age = int(_clamp(rng.gauss(38, 9), 20, 62))
        birth = date(signed_on.year - age, rng.randrange(1, 13), rng.randrange(1, 29))

        # Smoking: a lawful rating factor, and itself sex-correlated.
        p_smoke = 0.31 if sex == "M" else 0.24
        smoker = int(rng.random() < p_smoke)

        bmi_mean = 26.4 if sex == "M" else 24.6
        bmi = round(_clamp(rng.gauss(bmi_mean + 0.05 * (age - 38), 4.1), 15.0, 55.0), 1)

        hazardous = int(rng.random() < (0.09 if sex == "M" else 0.04))
        income = round(max(14000, rng.lognormvariate(math.log(income_mean), 0.32)), 0)

        return {"sex": sex, "occupation_code": occupation, "age": age,
                "birth_date": birth, "smoker": smoker, "bmi": bmi,
                "hazardous_sport": hazardous, "annual_income": income,
                "genetic_risk_marker": int(rng.random() < 0.021),
                "family_history_early_death": int(rng.random() < 0.14)}

    def health_history(self, borrower: dict, signed_on: date) -> list[dict]:
        """What the borrower actually has, and when it started.

        Incidence is integrated crudely over the years lived rather than
        simulated year by year: the point of this dataset is the legal
        treatment of the information, not an epidemiological model.
        """
        rng = self.rng_health
        age = borrower["age"]
        conditions = []
        for code, base, slope, share_f, smoke_mult, treatable in CONDITIONS:
            sex_mult = (share_f / 0.5) if borrower["sex"] == "F" else ((1 - share_f) / 0.5)
            if sex_mult <= 0:
                continue
            mult = sex_mult * (smoke_mult if borrower["smoker"] else 1.0)
            # Cumulative probability of ever having had it by this age.
            p = 0.0
            for a in range(20, age + 1):
                p += base * math.exp(slope * (a - 40)) * mult
            if rng.random() >= min(0.85, p):
                continue

            years_ago = rng.uniform(0.5, max(1.0, age - 20))
            diagnosed = signed_on - timedelta(days=int(years_ago * 365.25))
            treatment_ended = None
            if treatable and rng.random() < 0.86:
                duration = rng.uniform(0.4, 2.2)
                end = diagnosed + timedelta(days=int(duration * 365.25))
                if end < signed_on:
                    treatment_ended = end
            conditions.append({"code": code, "diagnosed_on": diagnosed,
                               "treatment_ended_on": treatment_ended})
        return conditions

    # -- the operation, and the borrower's response to the law ----------

    def loan(self, borrowers: list[dict], histories: list[list[dict]],
             signed_on: date) -> dict:
        """A mortgage, and the cover split across it.

        THE STRATEGIC STEP. A borrower who would have to declare something
        has a reason to keep the insured capital at or under the
        threshold, and two borrowers on one loan can do it by splitting
        the quotités. This is not fraud and nobody hides anything: the law
        says that below the line no question may be asked, so arranging to
        be below the line is using the law as written.
        """
        rng = self.rng_loan
        base = rng.lognormvariate(math.log(215000), 0.46)
        amount = round(_clamp(base, 60000, 900000), -3)
        term = rng.choice([180, 216, 240, 240, 264, 300, 300, 300, 336, 360])

        # Does anyone on this loan have something they would rather not
        # declare? Only conditions that would actually be declarable count
        # — one already covered by the droit à l'oubli gives no motive.
        motivated = False
        for borrower, history in zip(borrowers, histories):
            for condition in history:
                if self._forgotten(condition, signed_on):
                    continue
                if CONDITION_FACTORS[condition["code"]][0] >= 1.5:
                    motivated = True

        quotites = []
        if len(borrowers) == 2:
            # Default market behaviour: mostly 50/50 or 100/100.
            choice = rng.random()
            if choice < 0.46:
                quotites = [50.0, 50.0]
            elif choice < 0.78:
                quotites = [100.0, 100.0]
            else:
                a = rng.choice([30.0, 40.0, 60.0, 70.0, 75.0])
                quotites = [a, 100.0 - a]
        else:
            quotites = [100.0]

        # The response. Where a motive exists and the split would bring
        # each share under the threshold, take it.
        if motivated and rng.random() < 0.62 * self.selection:
            if len(borrowers) == 2 and amount * 0.5 <= self.lemoine_capital:
                quotites = [50.0, 50.0]
            elif len(borrowers) == 1 and amount > self.lemoine_capital:
                # A single borrower cannot split, but can insure less than
                # the whole loan and cover the rest another way.
                if amount * 0.85 <= self.lemoine_capital or rng.random() < 0.35:
                    quotites = [min(100.0, 100.0 * self.lemoine_capital / amount)]

        return {"amount": amount, "term_months": term, "signed_on": signed_on,
                "nominal_rate_pct": round(rng.uniform(2.9, 4.6), 2),
                "property_type": _weighted(rng, [("primary_residence", 78),
                                                 ("rental", 14),
                                                 ("secondary_residence", 8)]),
                "quotites": quotites}

    def _forgotten(self, condition: dict, on: date) -> bool:
        """Whether the droit à l'oubli has closed over this condition."""
        if condition["code"] not in FORGETTABLE:
            return False
        if condition["treatment_ended_on"] is None:
            return False
        years = (on - condition["treatment_ended_on"]).days / 365.25
        return years > self.oubli_years

    def regime(self, insured_capital: float, age_at_loan_end: int) -> dict:
        """Which legal regime governs this cover.

        Both loi Lemoine conditions must hold. The AND is the whole design
        of the provision and the reason the bunching is two-dimensional:
        a borrower can move the capital, and can also shorten the term.
        """
        capital_ok = int(insured_capital <= self.lemoine_capital)
        age_ok = int(age_at_loan_end < self.lemoine_age)
        return {"lemoine_capital_ok": capital_ok, "lemoine_age_ok": age_ok,
                "medical_questionnaire_allowed": int(not (capital_ok and age_ok))}

    def disclosure(self, history: list[dict], regime: dict,
                   signed_on: date) -> list[dict]:
        """What the insurer gets told, and why not, when not."""
        rng = self.rng_underwrite
        out = []
        for condition in history:
            if not regime["medical_questionnaire_allowed"]:
                reason = "lemoine_no_questionnaire"
            elif self._forgotten(condition, signed_on):
                reason = "right_to_be_forgotten"
            elif rng.random() < 0.06:
                # Concealment. Unlike the two above it is unlawful, and it
                # is the only one of the three the insurer may act on
                # afterwards. It is in the data because it is in the
                # world, at a rate low enough not to dominate.
                reason = "concealed"
            else:
                reason = None
            out.append({**condition, "disclosed": reason is None,
                        "non_disclosure_reason": reason})
        return out

    # -- underwriting and price ----------------------------------------

    def base_rate(self, borrower: dict, cover: dict) -> float:
        """The unisex base rate, as a percentage of initial capital.

        No sex term. That is Test-Achats, and it is the one constraint in
        this file that is a single missing line rather than a mechanism.
        """
        rate = 0.10
        rate += 0.0062 * max(0, borrower["age"] - 25)
        rate += 0.0009 * max(0, borrower["age"] - 45) ** 1.6
        rate *= 1.55 if borrower["smoker"] else 1.0
        rate *= OCCUPATION_FACTORS[borrower["occupation_code"]][0] ** 0.6
        if borrower["bmi"] and borrower["bmi"] > 30:
            rate *= 1.0 + 0.012 * (borrower["bmi"] - 30)
        rate *= 1.12 if borrower["hazardous_sport"] else 1.0
        if cover["incapacity_cover"]:
            rate *= 1.38
        return round(_clamp(rate, 0.05, 1.60), 4)

    def underwrite(self, declared: list[dict], base_rate: float) -> dict:
        """The incumbent tariff's decision on what it was told.

        The AERAS cap is the interesting branch: where it binds, the
        insurer charges less than the risk it has measured, and the
        difference is mutualised across the book. That gap is recorded so
        that `v_legal_blindness` can add it up.
        """
        rng = self.rng_underwrite
        if not declared:
            return {"outcome_code": "STANDARD", "surpremium_pct": 0.0,
                    "aeras_applied": 0, "aeras_capped": 0, "exclusion_applied": 0,
                    "final_rate_pct": base_rate}

        worst = max(CONDITION_FACTORS[c["code"]][0] for c in declared)
        in_grid = any(c["code"] in AERAS_GRID for c in declared)

        # Most declarations do not produce a loading. Treated hypertension,
        # a resolved depressive episode or chronic back pain are declared
        # by a large share of applicants and accepted at standard terms;
        # loading every one of them would put the surpremium rate near
        # half the book, where the market runs closer to one in eight.
        if worst < 1.45:
            return {"outcome_code": "STANDARD", "surpremium_pct": 0.0,
                    "aeras_applied": 0, "aeras_capped": 0, "exclusion_applied": 0,
                    "final_rate_pct": base_rate, "_raw_surpremium_pct": 0.0}

        # Loading roughly proportional to the excess mortality.
        raw_surpremium = 100.0 * (worst - 1.0) * rng.uniform(0.75, 1.15)

        outcome = "SURPREMIUM"
        exclusion = 0
        capped = 0
        aeras = int(in_grid and raw_surpremium > 25)

        if raw_surpremium > 320 and not in_grid:
            outcome, surpremium = "REFUSED", 0.0
        elif raw_surpremium > 240 and rng.random() < 0.45:
            outcome, surpremium = "ADJOURNED", 0.0
        else:
            surpremium = raw_surpremium
            if aeras and surpremium > self.aeras_cap:
                surpremium = self.aeras_cap
                capped = 1
                outcome = "AERAS_CAPPED"
            if rng.random() < 0.18:
                outcome, exclusion = "EXCLUSION", 1
                surpremium *= 0.55

        return {"outcome_code": outcome, "surpremium_pct": round(surpremium, 2),
                "aeras_applied": aeras, "aeras_capped": capped,
                "exclusion_applied": exclusion,
                "final_rate_pct": round(base_rate * (1 + surpremium / 100.0), 4),
                "_raw_surpremium_pct": round(raw_surpremium, 2)}

    # -- experience -----------------------------------------------------

    def true_risk(self, borrower: dict, history: list[dict]) -> tuple[float, float]:
        """Annual probabilities of a capital claim and of an incapacity claim.

        Computed from EVERYTHING, disclosed or not. This is the world; the
        insurer sees a redacted version of it.
        """
        age, sex = borrower["age"], borrower["sex"]
        # Gompertz-ish baseline, female, with the usual male multiplier.
        q = 0.000018 * math.exp(0.089 * age)
        if sex == "M":
            q *= 1.85
        q *= 1.9 if borrower["smoker"] else 1.0
        q *= OCCUPATION_FACTORS[borrower["occupation_code"]][0]
        q *= 1.35 if borrower["hazardous_sport"] else 1.0
        if borrower["genetic_risk_marker"]:
            q *= 1.7
        if borrower["family_history_early_death"]:
            q *= 1.25
        if borrower["bmi"] and borrower["bmi"] > 30:
            q *= 1.0 + 0.022 * (borrower["bmi"] - 30)

        incap = q * 6.2 * OCCUPATION_FACTORS[borrower["occupation_code"]][1]
        for condition in history:
            mortality_factor, incapacity_factor = CONDITION_FACTORS[condition["code"]]
            q *= mortality_factor ** 0.65
            incap *= incapacity_factor ** 0.65
        return min(0.25, q), min(0.40, incap)

    def substitutes(self, borrower: dict, underwriting: dict,
                    months: int) -> bool:
        """Whether the borrower switches insurer.

        The loi Lemoine allows it at any time. Whoever can get a better
        price elsewhere does, and who can get a better price elsewhere is
        exactly whoever the current insurer has over-charged relative to
        their true risk — which, after a questionnaire, means the healthy.
        """
        rng = self.rng_lapse
        p = 0.011 * (months / 12.0) * self.selection
        if underwriting["surpremium_pct"] == 0:
            p *= 2.4          # nothing to hide, everything to gain
        else:
            p *= 0.35         # an impaired risk cannot shop
        if borrower["age"] < 40:
            p *= 1.3
        return rng.random() < min(0.85, p)
