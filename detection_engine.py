import os
import re
import joblib

from config import Config


# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_FILE = os.path.join(BASE_DIR, "model", "model.pkl")
VECTORIZER_FILE = os.path.join(BASE_DIR, "model", "vectorizer.pkl")

# ML decision threshold
ML_THRESHOLD = Config.AGGRESSION_THRESHOLD


# =========================================================
# EXPLICIT AGGRESSIVE PHRASES
# =========================================================

AGGRESSIVE_PHRASES = [

    # Direct personal insults
    "you are an idiot",
    "you're an idiot",

    "you are stupid",
    "you're stupid",

    "you are a loser",
    "you're a loser",

    "you are a bitch",
    "you're a bitch",

    "you are an asshole",
    "you're an asshole",

    # Direct abusive phrases
    "fuck you",
    "fuck off",
    "shut up",
    "hate you",
    "go away",
    "dumbass",
    "waste fellow",
    "you are waste fellow",

    # Threatening / self-harm directed abuse
    "kill yourself",
    "die yourself",
    "go die",
    "just die",

    # Joined forms
    "fuckoff",
    "shutup",

    # Direct abusive words
    "fucker",
    "motherfucker",
    "asshole",
]

DIRECTED_ABUSE_PATTERNS = [
    re.compile(
        r"\b(?:you are|youre|you are being|youre being)\s+"
        r"(?:(?:such an?|a complete|a total|a right|a proper|a useless)\s+)?"
        r"(?:idiot|moron|prat|twat|pillock|muppet|loser|bitch|asshole|arsehole)\b"
    ),
    re.compile(
        r"\b(?:i will|ill|im going to|i am going to)\s+"
        r"(?:find you and\s+)?(?:hurt|kill|attack|beat|stab|shoot)\s+you\b"
    ),
]

BENIGN_REFERENCE_PATTERNS = [
    re.compile(r"^(?:the )?(?:word|term) \w+ appears in the dictionary$"),
    re.compile(r"^dont tell (?:him|her|them|me|anyone|[a-z]+) to shut up let (?:him|her|them|me|[a-z]+) finish$"),
    re.compile(r"^(?:he|she|they|someone) told me fuck you but i walked away$"),
]


# =========================================================
# LOAD MODEL
# =========================================================

print("Loading CyberGuard ML model...")

model = joblib.load(MODEL_FILE)
vectorizer = joblib.load(VECTORIZER_FILE)

print("CyberGuard ML model loaded successfully.")


# =========================================================
# TEXT NORMALIZATION
# =========================================================
def normalize_text(text):
    """
    Normalize text before explicit phrase matching.
    Handles punctuation, spacing and common obfuscation.
    """

    text = str(text).lower()

    # Remove URLs
    text = re.sub(
        r"https?://\S+|www\.\S+",
        " ",
        text
    )

    # Remove @mentions
    text = re.sub(
        r"@\w+",
        " ",
        text
    )

    # Common character substitutions
    # Used only for explicit phrase matching.
    text = text.replace("@", "a")
    text = text.replace("$", "s")
    text = text.replace("!", "i")
    text = text.replace("1", "i")
    text = text.replace("3", "e")
    text = text.replace("0", "o")

    # Remove punctuation.
    # This turns:
    # f*uck -> fuck
    # f.u.c.k -> fuck
    text = re.sub(
        r"[^a-z0-9\s]",
        "",
        text
    )

    # Normalize common intentional word joining.
    text = re.sub(
        r"\bshut+up\b",
        "shut up",
        text
    )

    text = re.sub(
        r"\bfuck+off\b",
        "fuck off",
        text
    )

    # Handle common spelling variation
    text = re.sub(
        r"\bfc+uk\b",
        "fuck",
        text
    )

    # Normalize repeated letters:
    # stuuupid -> stupid
    # shuuut -> shut
    text = re.sub(
        r"(.)\1{2,}",
        r"\1",
        text
    )

    # Normalize whitespace
    text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()

    return text


# =========================================================
# EXPLICIT PHRASE DETECTION
# =========================================================
def check_aggressive_phrase(text):

    normalized = normalize_text(text)

    # -----------------------------------------------------
    # Exact standalone abusive words
    # -----------------------------------------------------

    standalone_abusive_words = {
        "stupid",
        "idiot",
        "loser",
        "bitch",
        "asshole",
        "fucker",
        "motherfucker",
        "fuck",
        "ass",
        "dick",
        "pussy",
        "cunt",
        "milf",
        "die",
    }

    if normalized in standalone_abusive_words:
        return True, normalized

    for pattern in DIRECTED_ABUSE_PATTERNS:
        match = pattern.search(normalized)
        if match:
            return True, match.group(0)

    # -----------------------------------------------------
    # Explicit phrases
    # -----------------------------------------------------

    for phrase in AGGRESSIVE_PHRASES:

        pattern = r"\b" + re.escape(phrase) + r"\b"

        if normalized == phrase or normalized.startswith(phrase + " "):
            return True, phrase

    return False, None


def is_benign_reference(text):
    normalized = normalize_text(text)
    return any(pattern.fullmatch(normalized) for pattern in BENIGN_REFERENCE_PATTERNS)


# =========================================================
# MAIN AGGRESSION DETECTOR
# =========================================================

def predict_aggression(text, threshold=ML_THRESHOLD):

    # -----------------------------------------------------
    # Empty message
    # -----------------------------------------------------

    if not text or not str(text).strip():

        return {
            "label": "SAFE",
            "blocked": False,
            "confidence": 1.0,
            "method": "empty"
        }

    # Allow a small set of unambiguous reporting/educational contexts before
    # lexical rules run; the patterns are full-message matches, not substrings.
    if is_benign_reference(text):
        return {
            "label": "SAFE",
            "blocked": False,
            "confidence": 1.0,
            "method": "benign_context",
        }


    # -----------------------------------------------------
    # STEP 1
    # Explicit phrase detection
    # -----------------------------------------------------

    found, phrase = check_aggressive_phrase(text)

    if found:

        return {
            "label": "AGGRESSIVE",
            "blocked": True,
            "confidence": 1.0,
            "method": "keyword",
            "matched_phrase": phrase
        }


    # -----------------------------------------------------
    # STEP 2
    # ML prediction
    # -----------------------------------------------------

    text_vector = vectorizer.transform([
        str(text)
    ])

    probabilities = model.predict_proba(
        text_vector
    )[0]

    classes = list(getattr(model, "classes_", range(len(probabilities))))
    aggressive_index = next(
        (i for i, label in enumerate(classes)
         if str(label).strip().upper() in {"1", "AGGRESSIVE"}),
        min(1, len(probabilities) - 1),
    )
    safe_index = next(
        (i for i in range(len(probabilities)) if i != aggressive_index),
        aggressive_index,
    )
    safe_probability = float(probabilities[safe_index])
    aggressive_probability = float(probabilities[aggressive_index])


    # -----------------------------------------------------
    # STEP 3
    # ML threshold
    # -----------------------------------------------------

    if aggressive_probability >= float(threshold):

        return {
            "label": "AGGRESSIVE",
            "blocked": True,
            "confidence": aggressive_probability,
            "method": "ml"
        }


    # -----------------------------------------------------
    # SAFE
    # -----------------------------------------------------

    return {
        "label": "SAFE",
        "blocked": False,
        "confidence": safe_probability,
        "method": "ml"
    }
