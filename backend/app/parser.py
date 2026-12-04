import re
from typing import Any


CUSTOMER_PATTERNS = [
    ("Sharma Kirana", ["sharma kirana", "sharma ji", "sharma store", "sharma"]),
    ("Lakshmi Stores", ["lakshmi stores", "lakshmi store", "lakshmi kadai", "lakshmi"]),
    ("Patel Provision", ["patel provision", "patel mart", "patel bhai", "patel"]),
    ("Annapurna Mart", ["annapurna mart", "annapurna kirana", "annapurna"]),
]

SKU_PATTERNS = [
    ("fortune oil", ["fortune oil", "fortune mustard oil", "peela tel", "sarson tel", "kadugu ennai", "oil", "tel", "ennai"]),
    ("dhara oil", ["dhara oil", "dhara"]),
    ("aashirvaad atta", ["aashirvaad atta", "godhumai maavu", "atta", "maavu", "flour"]),
    ("basmati rice", ["basmati rice", "india gate", "basmati", "chawal", "arisi", "rice"]),
    ("madhur sugar", ["madhur sugar", "cheeni", "shakkar", "sarkarai", "sugar"]),
    ("toor dal", ["toor dal", "arhar dal", "thuvaram paruppu", "paruppu", "dal"]),
]


def detect_language(text: str) -> str:
    low = text.lower()
    tanglish_markers = ["-ku", "anuppunga", "vanthuruchu", "pannalama", "kadai", "arisi", "ennai", "sarkarai", "maavu", "illai", "illa"]
    if any(m in low for m in tanglish_markers):
        return "tanglish"
    hinglish_markers = ["ko ", "bhejo", "jama", "ruko", "nahi", "peti", "bora", "chawal", "cheeni", "karo", "haan", "bhai"]
    if any(m in low for m in hinglish_markers):
        return "hinglish"
    return "english"


def detect_voice_command(text: str) -> str | None:
    low = text.lower().strip()
    if any(w in low for w in ["undo", "wapas lo", "cancel last", "revert", "galti ho gayi"]):
        return "UNDO"
    if any(w in low for w in ["haan confirm", "yes confirm", "confirm karo", "confirm pannunga", "theek hai confirm", "ok confirm"]) or low in ("confirm", "yes", "haan", "ok", "sari"):
        return "CONFIRM"
    return None


def apply_barge_in_correction(text: str) -> tuple[str, str | None]:
    """
    Handles inline spoken corrections such as:
      '12... ruko 8 peti' -> '8 peti'
      '12 nahi 8 peti' -> '8 peti'
      '5000 nahi 4000 UPI' -> '4000 UPI'
      '12 illa 8 peti' -> '8 peti'
    """
    patterns = [
        r"\b(\d+)\s*(?:\.\.\.|,|—|-)?\s*(?:ruko|sorry|nahi|nai|illa|illai|wait|actually|make it)\s+(\d+)\b",
    ]
    cleaned = text
    corrected = None
    for pat in patterns:
        if re.search(pat, cleaned, flags=re.IGNORECASE):
            cleaned = re.sub(pat, r"\2", cleaned, flags=re.IGNORECASE)
            corrected = cleaned
    return cleaned, corrected


def parse_msme_utterance(text: str, language_hint: str = "hinglish") -> dict[str, Any]:
    cleaned, corrected = apply_barge_in_correction(text)
    low = cleaned.lower()
    lang = detect_language(cleaned) if language_hint == "auto" else (
        detect_language(cleaned) if detect_language(cleaned) != "english" else language_hint
    )

    customer_query = ""
    for cname, aliases in CUSTOMER_PATTERNS:
        if any(a in low for a in aliases):
            customer_query = cname
            break

    # Extract UPI amount
    upi_amount = 0.0
    upi_match = re.search(r"(?:₹|rs\.?\s*)?(\d[\d,]*)\s*(?:rupaye|rupees)?\s*(?:upi|jama|varavu|paid|payment)", low)
    if not upi_match:
        upi_match = re.search(r"(?:upi|jama|paid)\s*(?:of|:)?\s*(?:₹|rs\.?\s*)?(\d[\d,]*)", low)
    if upi_match:
        upi_amount = float(upi_match.group(1).replace(",", ""))

    # Extract items with quantities before SKU aliases
    items: list[dict[str, Any]] = []
    seen_skus: set[str] = set()
    # Find chunks like "<qty> [unit] <words>"
    for m in re.finditer(r"\b(\d+)\s+(?:peti|bora|bag|bags|kg|litre|liter|box|boxes)?\s*([a-z\s]{2,28})", low):
        qty = int(m.group(1))
        phrase = m.group(2).strip()
        if any(tok in phrase for tok in ["upi", "jama", "varavu", "rupaye", "rupees"]):
            continue
        for canonical_sku, aliases in SKU_PATTERNS:
            if canonical_sku in seen_skus:
                continue
            if any(a in phrase for a in aliases):
                seen_skus.add(canonical_sku)
                items.append({"sku_query": canonical_sku, "qty": qty})
                break

    return {
        "customer_query": customer_query,
        "items": items,
        "upi_received": upi_amount,
        "language": lang,
        "cleaned_text": cleaned,
        "corrected_input": corrected,
    }
