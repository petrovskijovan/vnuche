"""Keep every chat line Macedonian Cyrillic: the senior's transcript and the assistant's answer.

Whisper (language=mk) still writes some words in Latin ("Tato", "okej") or with Serbian/Russian
letters ("ћ", "ђ", "й"), and the model may copy a Latin contact name into its answer. `to_macedonian`
writes such words in Macedonian Cyrillic. It keeps what must stay Latin: medical abbreviations and
units (LDL, HbA1c, TSH, mmol/L, mmHg, SpO2) and anything with digits.
"""

import re

_FOREIGN_CYR = str.maketrans({
    "ћ": "ќ", "Ћ": "Ќ", "ђ": "ѓ", "Ђ": "Ѓ", "й": "ј", "Й": "Ј", "ё": "е", "Ё": "Е", "э": "е", "Э": "Е",
    "ы": "и", "Ы": "И", "щ": "ш", "Щ": "Ш", "ъ": "", "Ъ": "", "ь": "", "Ь": "",
    "ю": "ју", "Ю": "Ју", "я": "ја", "Я": "Ја", "і": "и", "І": "И", "ї": "ји", "є": "е", "ґ": "г",
})

_DIGRAPHS = [("dzh", "џ"), ("dž", "џ"), ("gj", "ѓ"), ("dj", "ѓ"), ("kj", "ќ"), ("lj", "љ"), ("nj", "њ"),
             ("sh", "ш"), ("ch", "ч"), ("zh", "ж"), ("dz", "ѕ")]
_LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyzčćšžđ",
                    ["а", "б", "ц", "д", "е", "ф", "г", "х", "и", "ј", "к", "л", "м", "н", "о", "п", "к", "р", "с",
                     "т", "у", "в", "в", "кс", "ј", "з", "ч", "ќ", "ш", "ж", "ѓ"]))

# Units and lowercase abbreviations that stay as written (upper-case abbreviations always stay).
# Not "na", "ca", "fe": in Latin-typed Macedonian "na" is the word "на". Na, Ca, Fe become На, Ца, Фе.
_KEEP = {"mmol", "µmol", "umol", "mmhg", "mg", "kg", "ml", "dl", "mm", "cm", "hba1c", "spo2", "egfr",
         "ft3", "ft4", "inr", "ggt", "ldl", "hdl", "crp", "psa", "tsh", "bpm"}
_WORD = re.compile(r"[A-Za-zČĆŠŽĐčćšžđ]+")


def _latin_word(word: str) -> str:
    low = word.lower()
    for a, b in _DIGRAPHS:
        low = low.replace(a, b)
    cyr = "".join(_LETTERS.get(ch, ch) for ch in low)
    if word.isupper() and len(word) > 1:
        return cyr.upper()
    return cyr[:1].upper() + cyr[1:] if word[:1].isupper() else cyr


def _keep(word: str, text: str, start: int, end: int) -> bool:
    if word.lower() in _KEEP:
        return True
    if len(word) >= 2 and word.isupper():  # LDL, TSH, CRP, GLU
        return True
    if any(ch.isupper() for ch in word[1:]):  # HbA1c, SpO2, mmHg, eGFR
        return True
    before, after = text[start - 1:start], text[end:end + 1]
    return before.isdigit() or after.isdigit() or before == "/" or after == "/"  # 7,2 mmol/L, HbA1c


def to_macedonian(text: str) -> str:
    if not text:
        return text
    text = text.translate(_FOREIGN_CYR)
    out, last = [], 0
    for m in _WORD.finditer(text):
        word = m.group(0)
        out.append(text[last:m.start()])
        out.append(word if _keep(word, text, m.start(), m.end()) else _latin_word(word))
        last = m.end()
    out.append(text[last:])
    return "".join(out)
