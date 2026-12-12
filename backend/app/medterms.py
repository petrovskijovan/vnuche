"""Everyday medical words -> what to look for in lab reports, findings and sensor data.

Seniors ask "колку ми е шеќерот?", the report says "Глукоза" or "GLU". This lexicon lets the server
find the right values and lets the grounding check accept everyday words for a lab test.

Each term has:
  key      short id
  spoken   word stems the senior may say (Cyrillic and Latin, lower case, matched as prefixes)
  report   test names and abbreviations as they appear in reports (OCR output may be Latin)
  vitals   sensor kinds (`vitals_readings.kind`: sys, dia, hr, spo2) when the term is a vital sign
  plain    one short Macedonian sentence saying what it is (no diagnosis, no advice)

Plain explanations are general knowledge only. Values and their meaning always come from the report.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Term:
    key: str
    spoken: tuple[str, ...]
    report: tuple[str, ...] = ()
    vitals: tuple[str, ...] = ()
    plain: str = ""


TERMS: list[Term] = [
    # ---- vital signs (watch and blood-pressure cuff) ----
    Term("blood_pressure", ("притис", "крвен прит", "pritis", "tenzij", "тензиј"),
         ("крвен притисок", "TA", "RR"), ("sys", "dia"),
         "Крвниот притисок е силата со која крвта притиска на крвните садови."),
    Term("pulse", ("пулс", "срцев ритам", "отчукув", "puls"), (), ("hr",),
         "Пулсот е колку пати срцето чука во една минута."),
    Term("oxygen", ("кислород", "сатурац", "оксиген", "kislorod", "saturac"), ("SpO2",), ("spo2",),
         "Сатурацијата покажува колку кислород има во крвта."),
    # ---- blood sugar ----
    Term("glucose", ("шеќер", "глукоз", "гликем", "sekjer", "seker", "secer", "glukoz", "glucos"),
         ("Глукоза", "Гликемија", "GLU", "Glucose", "Glukoza"), (),
         "Глукозата е шеќерот во крвта."),
    Term("hba1c", ("гликиран", "долгорочен шеќер", "хба1ц", "hba1c", "a1c"),
         ("HbA1c", "Гликиран хемоглобин", "Glycated hemoglobin"), (),
         "Гликираниот хемоглобин го покажува просечниот шеќер во последните три месеци."),
    # ---- fats ----
    Term("cholesterol", ("холестерол", "holesterol", "cholesterol"),
         ("Холестерол", "CHOL", "Cholesterol", "Holesterol"), (),
         "Холестеролот е вид маснотија во крвта."),
    Term("ldl", ("лош холестерол", "лдл", "ldl"), ("LDL", "LDL-холестерол", "LDL-C"), (),
         "LDL е таканаречениот лош холестерол."),
    Term("hdl", ("добар холестерол", "хдл", "hdl"), ("HDL", "HDL-холестерол", "HDL-C"), (),
         "HDL е таканаречениот добар холестерол."),
    Term("triglycerides", ("триглицерид", "маснотии", "trigliceri", "triglycer"),
         ("Триглицериди", "TG", "TRIG", "Triglycerides"), (),
         "Триглицеридите се маснотии во крвта."),
    # ---- blood count ----
    Term("hemoglobin", ("хемоглобин", "анемиј", "hemoglobin", "anemij"),
         ("Хемоглобин", "HGB", "Hb", "Hemoglobin"), (),
         "Хемоглобинот го носи кислородот во крвта."),
    Term("rbc", ("еритроцит", "црвени крвни", "eritrocit"), ("Еритроцити", "RBC", "Erythrocytes"), (),
         "Еритроцитите се црвените крвни зрнца."),
    Term("wbc", ("леукоцит", "бели крвни", "leukocit"), ("Леукоцити", "WBC", "Leukocytes"), (),
         "Леукоцитите се белите крвни зрнца што се борат против инфекции."),
    Term("platelets", ("тромбоцит", "trombocit"), ("Тромбоцити", "PLT", "Platelets"), (),
         "Тромбоцитите помагаат крвта да се згрутчи."),
    Term("hematocrit", ("хематокрит", "hematokrit"), ("Хематокрит", "HCT", "Hematocrit"), (),
         "Хематокритот е делот од крвта што го сочинуваат црвените крвни зрнца."),
    # ---- kidneys ----
    Term("creatinine", ("креатинин", "бубрез", "kreatinin", "creatinin", "bubrez"),
         ("Креатинин", "CREA", "Creatinine", "Kreatinin"), (),
         "Креатининот покажува како работат бубрезите."),
    Term("urea", ("уреа", "urea"), ("Уреа", "UREA", "BUN"), (), "Уреата покажува како работат бубрезите."),
    Term("egfr", ("гломерул", "егфр", "egfr"), ("eGFR", "Гломеруларна филтрација"), (),
         "eGFR покажува колку добро бубрезите ја прочистуваат крвта."),
    Term("uric_acid", ("мочна киселина", "урична", "mocna kiselina"),
         ("Мочна киселина", "URIC", "Uric acid"), (), "Мочната киселина е поврзана со гихт."),
    # ---- liver ----
    Term("liver", ("црн дроб", "хепар", "ast", "alt", "ггт", "ggt", "трансаминаз", "crn drob"),
         ("AST", "ALT", "GGT", "АСТ", "АЛТ", "ГГТ", "Трансаминази"), (),
         "AST, ALT и GGT покажуваат како работи црниот дроб."),
    Term("bilirubin", ("билирубин", "bilirubin"), ("Билирубин", "BIL", "Bilirubin"), (),
         "Билирубинот покажува како работи црниот дроб."),
    # ---- thyroid ----
    Term("thyroid", ("штитна", "тироид", "тсх", "tsh", "stitna", "tiroid"),
         ("TSH", "ТСХ", "FT4", "fT4", "FT3", "T4", "T3"), (),
         "TSH покажува како работи штитната жлезда."),
    # ---- minerals and vitamins ----
    Term("iron", ("железо", "феритин", "zelezo", "feritin"), ("Железо", "Fe", "Феритин", "Ferritin"), (),
         "Железото е потребно за создавање крв."),
    Term("potassium", ("калиум", "kalium", "kalij"), ("Калиум", "K", "Potassium"), (),
         "Калиумот е важен за срцето и мускулите."),
    Term("sodium", ("натриум", "natrium", "натрий"), ("Натриум", "Na", "Sodium"), (),
         "Натриумот е сол во крвта."),
    Term("calcium", ("калциум", "kalcium"), ("Калциум", "Ca", "Calcium"), (), "Калциумот е важен за коските."),
    Term("vitamin_d", ("витамин д", "vitamin d"), ("Витамин D", "Vitamin D", "25-OH"), (),
         "Витаминот D е важен за коските."),
    Term("vitamin_b12", ("б12", "b12"), ("Витамин B12", "B12", "Vitamin B12"), (),
         "Витаминот B12 е важен за крвта и нервите."),
    # ---- inflammation, clotting, prostate, urine ----
    Term("crp", ("црп", "crp", "воспаление", "vospalenie"), ("CRP", "ЦРП", "C-реактивен протеин"), (),
         "CRP покажува дали има воспаление во телото."),
    Term("esr", ("седиментац", "sedimentac"), ("Седиментација", "SE", "ESR"), (),
         "Седиментацијата покажува дали има воспаление во телото."),
    Term("inr", ("инр", "inr", "разредув", "згрутчув"), ("INR", "ИНР", "PT"), (),
         "INR покажува колку брзо се згрутчува крвта."),
    Term("psa", ("простат", "пса", "psa", "prostat"), ("PSA", "ПСА"), (), "PSA е анализа за простатата."),
    Term("urine", ("урина", "мочка", "urina"), ("Урина", "Урин", "Urine"), (), "Анализа на урината."),
]

_WORD = re.compile(r"[^\w]+")


def _norm(s: str) -> str:
    s = s.lower().replace("ѐ", "е").replace("ѝ", "и")
    return " " + _WORD.sub(" ", s).strip() + " "


def _has_report(name: str, raw: str, normed: str) -> bool:
    """Is the report name `name` a whole word of the text? Names of one or two letters (K, Na, Ca,
    TA, SE, Hb) must be written with a capital, or "na" and "se" in a Latin sentence would match."""
    if len(name) > 2:
        return _norm(name) in normed
    pat = rf"(?<!\w){re.escape(name)}(?!\w)"
    return any(not m.group().islower() for m in re.finditer(pat, raw or "", re.IGNORECASE))


def lookup(text: str | None) -> Term | None:
    """The term the senior or the model named: an everyday word, a report name or an abbreviation."""
    if not text or not text.strip():
        return None
    t = _norm(text)
    best, best_len = None, 0
    for term in TERMS:  # the longest match wins: "лош холестерол" beats "холестерол"
        hits = [len(stem) for stem in term.spoken if (" " + stem) in t]
        hits += [len(r) for r in term.report if _has_report(r, text, t)]  # report names match whole words
        if hits and max(hits) > best_len:
            best, best_len = term, max(hits)
    return best


def matches_test(term: Term, test_name: str) -> bool:
    """Does a lab value's `test_name` (as written in the report) belong to this term?"""
    name = _norm(test_name)
    if any(_has_report(r, test_name, name) for r in term.report):
        return True
    return any((" " + stem) in name for stem in term.spoken if len(stem) >= 4)


def mentioned(test_name: str, answer: str) -> bool:
    """Does the spoken answer talk about this lab test, by its name or an everyday word?"""
    a = _norm(answer)
    if _norm(test_name)[:6].strip() and _norm(test_name)[:6] in a:  # " глуко" in " глукозата ..."
        return True
    for term in TERMS:
        if term.vitals or not matches_test(term, test_name):
            continue
        if any((" " + stem) in a for stem in term.spoken) or any(_has_report(r, answer, a) for r in term.report):
            return True
    return False


def sentences_about(term: Term, texts: list[str]) -> list[str]:
    """Sentences of free text (doctor's notes, finding summaries) that mention the term."""
    out = []
    for text in texts:
        for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
            if sentence.strip() and (lookup(sentence) == term or matches_test(term, sentence)):
                out.append(sentence.strip())
    return out


def asr_hints() -> list[str]:
    """Everyday words that help Whisper spell health questions right."""
    return ["шеќер", "притисок", "холестерол", "хемоглобин", "креатинин", "триглицериди", "пулс",
            "сатурација", "штитна жлезда"]
