# borrower-insurance

A synthetic portfolio, a tariff and a set of studies for **French
mortgage borrower insurance** (*assurance emprunteur*) — a product where
the law names true predictors and forbids their use, and still requires
the price to be sound.

Everything here is synthetic. No policyholder data was used, and none is
required to run it.

Released under the [MIT License](LICENSE) — use it, fork it, ship it.

> Code, schema and documentation are in English. French terms are kept
> where they name a specific legal instrument: the *quotité* is the share
> of the loan a borrower insures, *ITT* and *IPT* are the incapacity and
> invalidity guarantees, *PTIA* is total and irreversible loss of
> autonomy, and *AERAS* is the convention governing applicants with an
> aggravated health risk.

---

## Quick start

```bash
pip install -r requirements.txt

python3 populate.py 30000 --rebuild     # build and fill insurance.db  (~4 s)
sqlite3 insurance.db < sql/checks.sql   # 9 sections, 7 of them blocking
python3 export_dataset.py               # dictionary-driven CSV export
python3 train.py                        # the tariff, and what the law costs it
python3 unisex_leakage.py               # how much of `sex` the tariff rebuilds
python3 adverse_selection.py            # bunching, switching, and the spiral
python3 llm_rationales.py load          # the versioned decision letters

uvicorn api:app --port 8000             # pricing service
python3 demo_applications.py            # ten applications, on every legal edge
open http://localhost:8000/             # bilingual console (EN / FR)
```

`python3 predict.py --sample 3` prices three covers from the test split
and prints both letters side by side.

`insurance.db` is about 40 MB and rebuilds from the seed in four seconds,
so it is git-ignored along with `export/`, `models/` and `examples/`.
`letters/` is versioned: it is the one thing a seed cannot rebuild, so a
full restore is `populate.py --rebuild` followed by
`llm_rationales.py load`.

---

## Why this is not the other three repositories

It is the fourth in a family. The others score consumer credit, screen
job applications, and warn about deterioration on a hospital ward. All
three ask some version of *should this variable be in the model*.

Insurance inverts the question. **Differentiating between risks is not a
failure mode here; it is the product.** An insurer that charged everyone
the same would not be fair, it would be insolvent — the good risks would
leave and the bad ones would stay. Solvency II requires the price to be
adequate.

And the law reaches in anyway, names variables that genuinely predict the
risk, and forbids their use. Not because they are bad predictors —
because using them would put insurance, and therefore housing, out of
reach of people who have already had enough happen to them.

| Instrument | What it does | Mechanism |
|---|---|---|
| **Test-Achats** (CJEU C-236/09, in force 21 Dec 2012) | sex may not differentiate premiums | a column is removed |
| **Loi Lemoine** (28 Feb 2022) | no medical questionnaire below €200,000 insured and before age 60 at loan end | information is never collected |
| **Droit à l'oubli** (Lemoine, 5 years) | a treated cancer or hepatitis C must not be declared | information exists and may not be used |
| **AERAS** | surpremium capped for aggravated risks | the price is capped below the measured risk |
| **Code civil art. 16-13** | no predictive genetic testing, at all | prohibited outright |

Only the first resembles the other three. The rest are the state
destroying information on purpose, or forbidding a price it knows to be
technically correct.

**This repository takes no position on whether that is right.** Every one
of these rules exists because a real person could not buy a flat. What it
does is measure what they cost, who pays, and how much of the banned
variable the tariff reconstructs regardless.

### One legal subtlety worth the schema it takes

Test-Achats bans sex from **premiums**. It does not abolish the fact that
women live longer, and an insurer ignoring that in its technical
provisions would breach Solvency II from the other direction.

So the same column is unlawful in one calculation and required in the
next. `sex` is joined by `v_technical_provisions` and by nothing else, and
`sql/checks.sql` verifies both halves — that it never reaches the pricing
view, and that it does reach the provisions view.

---

## The finding: a ban on a column is not a ban on the information

`unisex_leakage.py` fits a model to predict **sex** from the lawful rating
factors alone — the tariff has never seen the column.

**It recovers it at AUC 0.819.** A perfectly blinded tariff would score
0.5.

| Rating factor, alone | AUC for predicting sex |
|---|---:|
| `occupation_code` | 0.786 |
| `occupation_category` | 0.760 |
| `manual_work` | 0.669 |
| `bmi` | 0.618 |
| `annual_income` | 0.533 |

Occupation does nearly all of it, and that correlation is the French
labour market: 87% of nursing staff are women, 91% of construction
workers are men. It predates the ruling by a century and cannot be
removed from the tariff without removing occupation, which is a lawful,
material and universally used rating factor.

The consequence shows up in the price. Under a tariff in which sex
appears nowhere, **men are charged 17.4% more than women on average**.
Within a single occupation the gap narrows — 2.2% among *professions
libérales*, 5.6% among executives — but does not close, because smoking
and age carry the rest.

### The cross-subsidy, stated plainly

| Sex | Cover-years | Premium / cover-year | Claim cost / cover-year | Ratio |
|---|---:|---:|---:|---:|
| F | 7,219 | €550 | €417 | **1.319** |
| M | 6,697 | €641 | €799 | **0.802** |

Women pay 1.32 times their cost; men pay 0.80 times theirs. That is not
malpractice, it is arithmetic: the Court decided the cost of male
mortality should be shared, and sharing it means women fund part of it.
The figure is worth publishing precisely **because** it is the intended
effect and nobody ever states its size.

### What a regulator should take from this

Checking that `sex` is absent from the tariff is checking the wrong
thing. It is absent, and recoverable at 0.82 from what remains. The
enforceable question is not which variables went in — it is what came
out, by group, which is the table above.

That is an argument for measuring outcomes rather than auditing inputs,
and it is the same conclusion the recruitment repository in this family
reaches from the opposite direction.

---

## What the law costs the tariff

`train.py` fits three models. The third cannot be sold and exists only so
that the cost is a number rather than an opinion.

| Model | Test AUC | 95% interval |
|---|---:|---|
| lawful (everything permitted) | 0.864 | [0.844, 0.883] |
| lawful, no medical (the Lemoine segment) | 0.860 | [0.841, 0.879] |
| **unlawful oracle** (sex, genetics, true health) | 0.869 | [0.850, 0.887] |

Cost of the entire body of law: **+0.005 AUC**. Cost of the Lemoine
blindness alone: **+0.004 AUC**.

Both are small, and saying so plainly matters more than burying it. The
banned variables are real predictors *and* they are largely recoverable
from the permitted ones. The law removes very little discriminating
power. What it removes is the ability to charge an individual for it —
which is what it was for.

---

## Adverse selection: the subject who responds

None of the other three repositories has this. There, the person being
scored does not act on the model. Here they do, twice, and both routes
were opened by the same statute.

**Bunching.** The loi Lemoine gives a bright line at €200,000. Two
borrowers can split a €380,000 loan 50/50 and neither is asked a single
medical question.

| Insured capital | Covers | With a health condition |
|---|---:|---:|
| €180–190k | 1,537 | 63.7% |
| €190–200k | 1,425 | 61.7% |
| **€200–210k** | **1,852** | **74.0%** |
| €210–220k | 1,033 | 57.1% |

The band at the threshold holds **51% more covers than its immediate
neighbours**, and 74.0% of them carry a health condition against 61.9%
across the rest of the window. Volume alone could be a round-number
effect. Volume *and* a health gradient is people using the law as
written — nobody is hiding anything, and nothing here is fraud.

**Switching.** The same statute lets any borrower terminate at any moment.

| | Covers | With a surpremium | Mean rate |
|---|---:|---:|---:|
| Stayed | 44,877 | 22.4% | 0.363% |
| Switched insurer | 2,403 | **2.5%** | **0.259%** |

The insurer is not losing customers at random. It is losing the ones it
was making money on, and keeping the ones it priced at a cap it was not
allowed to exceed. The book it keeps costs 3.7% more per cover-year than
the book it wrote — which has to be recovered from the remaining
customers, which raises their price, which gives the cheapest of *them* a
reason to leave.

That is the spiral, and it requires nobody to behave badly. Every party
is acting reasonably and within the law. What actually stops it is not
clever pricing: it is that switching costs effort, that lenders impose
equivalence requirements, and that most borrowers never look again after
signing. A market held together by customer inertia is held together, but
it is worth being honest about what is doing the holding.

`--selection-intensity 0` turns both behaviours off. The bunching
disappears and the health gradient flattens, which is how you check that
the finding is about behaviour rather than about a bug.

---

## Two things this repository refuses to report

**No loss ratio.** Anywhere. The loi Lemoine has been in force since June
2022, so neither this dataset nor the French market has more than four
years of experience on a product that runs for twenty. Premiums accrue
over the whole term while a death claim can fall in year one, so claims
over premiums-collected-so-far is not an underwriting result. Frequency
and cost per cover-year are reported instead.

**No naive comparison of the two regimes.** The obvious table — Lemoine
segment against underwritten segment — shows a 3.8× difference in claim
frequency and is almost entirely confounding. The regime is *defined* by
insured capital and by age at loan end, two of the strongest risk factors
in the book.

`v_regime_matched` compares within bands of age, capital **and term**. The
third band was added after the first version reported that the medically
underwritten segment ran *worse* — an artefact of amortisation, since a
shorter loan has repaid more capital when an early death claim lands.
Even with three bands the overlap is thin, and that thinness is the
finding: outside a narrow range there is no comparison to be made, and an
insurer reporting that its Lemoine segment runs better has reported the
definition of the segment.

---

## Two letters per decision, and the wall between them

Every underwriting decision produces two letters, and French practice
keeps them strictly apart. The insurer's medical service holds the
questionnaire; the broker, the branch and the lender do not.

| | Recipient | Standard |
|---|---|---|
| `borrower_text` | the applicant | **may** state the medical ground — it is their information |
| `lender_text` | the bank | whether cover was granted and at what rate. **Never why.** |

The fraud repository in this family has the same two-text structure for
the opposite reason. There the second text is vague because an adversary
reads it; here it is vague because a third party has no right to it.

47,202 pairs come from the template engine. **191 are written by a
language model**, over all five grounds, and `decided_by` records which.

Three checks run at load, and two of them are legal rather than
editorial:

- **the lender's letter must not name a medical ground** — a letter that
  does has breached confidentiality, and the breach is not undone by the
  loan completing;
- **an adverse letter must offer the AERAS route** — refused, loaded or
  restricted, the applicant is entitled to a second and third level of
  examination, and a letter that omits it removes the route from exactly
  the person it exists for;
- neither letter may name a condition covered by the droit à l'oubli.

**7 of 200 were rejected, every one for the missing AERAS notice.** Those
are real defects: an applicant loaded for a declared condition, told the
price and not told they could contest it.

Getting there took two passes, and the first was wrong in a way this
repository has now hit three times. The word list matched `traitement`
as a bare token and rejected five letters reading *"traitement du
dossier en cours"* — the ordinary administrative sense, disclosing
nothing. And a thirty-character floor on the lender's letter rejected
eight correct refusals, because *"Garantie non accordée."* is
twenty-two characters and says everything it is entitled to say.

---

## The service

```bash
uvicorn api:app --port 8000
```

`POST /quote` decides which legal regime governs the application — the
regime is not a caller option, it follows from the insured capital and
the age at the end of the loan — and prices it under that regime.

Four refusals, three of them legal:

**It rejects health data where the loi Lemoine forbids collecting it.**
Not ignores — rejects, with a 422. Ignoring it would mean the service had
received and held data it was not allowed to ask for.

**It has no field for sex.** Test-Achats has banned it from premiums
since December 2012, so there is nothing to send. `/reserving-note`
explains why the same variable stays lawful in technical provisions.

**It discards a condition covered by the droit à l'oubli** and says so in
a warning, rather than silently pricing on it.

**It will not issue an adverse decision without the AERAS notice** — that
one raises a 500, because a decision letter missing it is not a response
worth returning.

The ten demonstration applications sit on both sides of every line: just
under and just over the €200,000 threshold, ending just before and just
after 60, split 50/50 to fall under, a loading that meets the AERAS cap
at 190% and is cut to 100%, a cancer treated in 2016 that the service
throws away, and one that submits health data where it may not be asked
for.

---

## What is in the box

| File | Role |
|---|---|
| `sql/schema.sql` | 18 tables, 5 triggers, 8 views, 50 exported columns |
| `sql/reference_data.sql` | legal parameters with their sources, rating tables, 55 dictionary entries |
| `sql/checks.sql` | 9 sections, 7 blocking — several test legality, not just integrity |
| `insurance/generator.py` | people, loans, the strategic response, underwriting, claims |
| `insurance/features.py` | the lawful rating factors, and who banned each of the others |
| `insurance/evaluation.py` | metrics, calibration, premium adequacy by segment |
| `populate.py` | fills the database, reading the legal parameters from it |
| `export_dataset.py` | dictionary-driven CSV export |
| `train.py` | three tariffs, and the gap between them |
| `unisex_leakage.py` | how much of a banned variable the lawful tariff rebuilds |
| `adverse_selection.py` | bunching, switching, and what it costs to stand still |
| `insurance/letter.py` | the two letters, and the wall between them |
| `llm_rationales.py` | export/load of the LLM letters, and the confidentiality guard |
| `predict.py` | price one cover, with both letters side by side |
| `api.py` | pricing service: the regime, the price, and what it refuses |
| `demo_applications.py` | ten applications, on every legal edge |
| `console.html` | bilingual try-it console (EN / FR) |

Legal parameters live in a table with their sources rather than in the
code. Moving the Lemoine threshold to €150,000 is one `UPDATE` and one
rebuild, and the whole portfolio reorganises around the new line.

---

## What this repository does not claim

**The risk factors are plausible, not an insurer's tariff.** Mortality and
incapacity multipliers are orders of magnitude consistent with published
underwriting practice; none is taken from anyone's book.

**The legal parameters are real and cited.** Every row of
`legal_parameter` carries its source. Where this repository interprets a
rule rather than implementing a number — the exact operationalisation of
the droit à l'oubli clock, the AERAS ceiling as a percentage of the base
rate — the comment says so.

**The generator's treatment model is crude.** Antibiotics-and-outcome
style feedback is not attempted: health drives claims, claims do not feed
back into health. A serious model of that would be a different project.

**The strategic response is calibrated to nothing.** The market bunching
around €200,000 is real and documented; its exact magnitude here is a
parameter, which is why it is a parameter and why setting it to zero is
the first thing the studies check.
