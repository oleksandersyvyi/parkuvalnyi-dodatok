import re

CYRILLIC_LOOKALIKES = str.maketrans("АВЕІКМНОРСТХ", "ABEIKMHOPCTX")
PLATE_PATTERN = re.compile(r"^[0-9A-Z]{2,12}$")
UA_PLATE_LETTERS = frozenset("ABCEHIKMOPTX")
LETTER_POSITIONS = frozenset({0, 1, 6, 7})
LETTER_FROM_DIGIT = {"0": "O", "1": "I", "4": "A", "8": "B"}
DIGIT_FROM_LETTER = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6", "B": "8"}
MAX_CORRECTIONS = 2
NOT_PLATE_CHARS = re.compile(r"[^0-9A-ZА-ЯІЇЄҐ]")
SEPARATORS = re.compile(r"[\s\-]")


def canonical_plate(cleaned: str) -> str:
    if len(cleaned) != 8:
        return cleaned
    candidate = "".join(
        LETTER_FROM_DIGIT.get(char, char) if index in LETTER_POSITIONS else DIGIT_FROM_LETTER.get(char, char)
        for index, char in enumerate(cleaned)
    )
    corrections = sum(1 for before, after in zip(cleaned, candidate) if before != after)
    standard = candidate[2:6].isdigit() and all(candidate[index] in UA_PLATE_LETTERS for index in LETTER_POSITIONS)
    return candidate if standard and corrections <= MAX_CORRECTIONS else cleaned


def registered_plate(value: str) -> str | None:
    canonical = canonical_plate(SEPARATORS.sub("", value).upper().translate(CYRILLIC_LOOKALIKES))
    return canonical if PLATE_PATTERN.fullmatch(canonical) else None


def plate_candidates(raw_text: str) -> list[str]:
    cleaned = NOT_PLATE_CHARS.sub("", raw_text.upper()).translate(CYRILLIC_LOOKALIKES)
    candidates: list[str] = []
    for candidate in (cleaned, canonical_plate(cleaned)):
        if PLATE_PATTERN.fullmatch(candidate) and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def display_plate(plate: str) -> str:
    if len(plate) == 8 and plate[:2].isalpha() and plate[2:6].isdigit() and plate[6:].isalpha():
        return f"{plate[:2]} {plate[2:6]} {plate[6:]}"
    return plate
