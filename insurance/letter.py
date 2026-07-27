"""Two letters per underwriting decision, for two recipients.

**The letters are French**, because they are sent to a French applicant
and to a French lender. Only the code around them is English, and they
are accented French for the same data-quality reason as everywhere else
in this family: a corpus of unaccented clauses teaches a model to write
unaccented French.

THE SEPARATION THIS MODULE IMPLEMENTS
-------------------------------------
The insurer's medical service holds the health questionnaire. The broker,
the branch and the lender do not. Medical confidentiality does not lapse
because a mortgage is waiting, so:

  borrower_text  goes to the applicant. May state the ground, including
                 the medical one, because it is their information.
  lender_text    goes to the bank. States whether cover was granted and
                 at what rate. Never why.

The fraud repository in this family has the same two-text structure for
the opposite reason — there the second text is vague because an adversary
reads it. Here it is vague because a third party has no right to it.

WHAT THE APPLICANT'S LETTER MUST CONTAIN
----------------------------------------
Wherever cover is refused, loaded or restricted, the letter has to tell
the applicant that the AERAS convention exists and that the file can go
to its second and third levels. A decision letter that omits it is not
merely terse: it removes the route the convention was created to open,
from exactly the applicant it was created for.
"""

from __future__ import annotations

import random

BORROWER_OPENING = {
    "standard": [
        "Votre demande d'assurance emprunteur est acceptée aux conditions standard.",
        "Nous vous confirmons la prise en charge de votre demande, sans majoration.",
        "Votre dossier a été accepté au tarif normal.",
    ],
    "medical_loading": [
        "Votre demande est acceptée, moyennant une majoration de cotisation.",
        "Nous acceptons votre dossier, avec une surprime sur la garantie décès.",
        "Votre couverture est accordée, assortie d'une majoration tarifaire.",
    ],
    "aeras_capped": [
        "Votre demande est acceptée, avec une majoration plafonnée au titre de la convention AERAS.",
        "Nous acceptons votre dossier ; la majoration applicable a été ramenée au plafond conventionnel AERAS.",
    ],
    "exclusion": [
        "Votre demande est acceptée, avec une exclusion de garantie.",
        "Nous accordons la couverture, en excluant certains risques du champ de la garantie.",
    ],
    "adjourned": [
        "L'examen de votre demande est ajourné.",
        "Nous ne sommes pas en mesure de statuer en l'état sur votre demande.",
    ],
    "refused": [
        "Nous ne pouvons pas donner une suite favorable à votre demande d'assurance.",
        "Après examen, votre demande d'assurance emprunteur ne peut être acceptée.",
    ],
}

# The medical ground, stated to the applicant and to nobody else.
BORROWER_GROUND = {
    "medical_loading": "Cette décision tient aux éléments de santé que vous avez déclarés lors de l'instruction.",
    "aeras_capped": "Cette décision tient aux éléments de santé déclarés ; la convention AERAS limite ce qui peut vous être facturé à ce titre.",
    "exclusion": "L'exclusion porte sur les suites de l'affection que vous avez déclarée.",
    "adjourned": "Des éléments médicaux complémentaires nous sont nécessaires pour statuer.",
    "refused": "Le niveau de risque médical apprécié par notre service médical ne permet pas la prise en charge.",
    "standard": "",
}

# Compulsory wherever the decision is adverse.
AERAS_ROUTE = [
    "Vous pouvez demander le réexamen de votre dossier aux deuxième et troisième niveaux de la convention AERAS.",
    "La convention AERAS vous ouvre un droit au réexamen de ce dossier ; vous pouvez en faire la demande auprès de notre service médical.",
    "Ce dossier peut être réexaminé dans le cadre de la convention AERAS, dont les deuxième et troisième niveaux vous sont ouverts.",
]

BORROWER_CLOSING = [
    "Notre service médical se tient à votre disposition pour tout échange sur cette décision.",
    "Vous pouvez nous écrire sous pli confidentiel à l'attention du médecin-conseil.",
    "Cette décision vous est adressée à titre personnel et confidentiel.",
]

# To the lender. Result and price. Nothing else.
LENDER_TEXT = {
    "standard": [
        "Garantie accordée aux conditions standard. Taux applicable : {rate:.3f} % du capital initial assuré.",
        "Adhésion acceptée sans réserve. Taux : {rate:.3f} % du capital initial assuré.",
    ],
    "medical_loading": [
        "Garantie accordée. Taux applicable : {rate:.3f} % du capital initial assuré.",
        "Adhésion acceptée. Taux retenu : {rate:.3f} % du capital initial assuré.",
    ],
    "aeras_capped": [
        "Garantie accordée. Taux applicable : {rate:.3f} % du capital initial assuré.",
        "Adhésion acceptée. Taux : {rate:.3f} % du capital initial assuré.",
    ],
    "exclusion": [
        "Garantie accordée avec restriction de couverture. Taux : {rate:.3f} % du capital initial assuré.",
        "Adhésion acceptée, périmètre de garantie restreint. Taux : {rate:.3f} % du capital initial assuré.",
    ],
    "adjourned": [
        "Instruction en cours. Aucune garantie n'est acquise à ce jour.",
        "Dossier en cours d'examen. Pas de couverture à ce stade.",
    ],
    "refused": [
        "Garantie non accordée.",
        "Adhésion non retenue. Aucune couverture n'est acquise.",
    ],
}


def ground_for(underwriting: dict, questionnaire_allowed: bool) -> str:
    """The coded ground, from the decision alone.

    Where the loi Lemoine forbade the questionnaire there is no medical
    ground to state, because there was no medical information: such a
    file can only be `standard`.
    """
    outcome = underwriting["outcome_code"]
    if outcome == "REFUSED":
        return "refused"
    if outcome == "ADJOURNED":
        return "adjourned"
    if not questionnaire_allowed:
        return "standard"
    if underwriting.get("exclusion_applied"):
        return "exclusion"
    if underwriting.get("aeras_capped"):
        return "aeras_capped"
    if (underwriting.get("surpremium_pct") or 0) > 0:
        return "medical_loading"
    return "standard"


def write(ground: str, final_rate_pct: float, rng: random.Random) -> tuple[str, str, int]:
    """The two letters and whether the AERAS route was offered."""
    parts = [rng.choice(BORROWER_OPENING[ground])]
    if BORROWER_GROUND[ground]:
        parts.append(BORROWER_GROUND[ground])
    adverse = ground != "standard"
    if adverse:
        parts.append(rng.choice(AERAS_ROUTE))
    parts.append(rng.choice(BORROWER_CLOSING))
    borrower = " ".join(parts)

    lender = rng.choice(LENDER_TEXT[ground]).format(rate=final_rate_pct)
    return borrower, lender, int(adverse)
