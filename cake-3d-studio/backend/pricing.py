import re


FLAVOR_RATES_PER_KG = (
    (re.compile(r"chocolate\s*truffle", re.IGNORECASE), 800),
    (re.compile(r"red\s*velvet", re.IGNORECASE), 850),
    (re.compile(r"strawberry", re.IGNORECASE), 750),
    (re.compile(r"butterscotch", re.IGNORECASE), 700),
    (re.compile(r"chocolate", re.IGNORECASE), 700),
    (re.compile(r"vanilla|cream", re.IGNORECASE), 600),
)


def _weight_in_kg(value: str) -> float:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kgs|g|gram|grams)?", str(value), re.IGNORECASE)
    if match is None:
        return 1.0
    amount = float(match.group(1))
    return amount / 1000 if re.match(r"^(g|gram)", match.group(2) or "", re.IGNORECASE) else amount


def estimate_cake_price(flavor: str, weight: str, design: str, shape: str) -> dict[str, int]:
    rate = next((price for pattern, price in FLAVOR_RATES_PER_KG if pattern.search(flavor)), 650)
    base_price = round(rate * _weight_in_kg(weight))
    shape_addon = 100 if shape in {"square", "heart"} else 0
    custom_design_addon = 150 if re.search(r"\b(drip|fondant|custom|theme)\b", design, re.IGNORECASE) else 0
    return {
        "base_price": base_price,
        "shape_addon": shape_addon,
        "custom_design_addon": custom_design_addon,
        "total_price": base_price + shape_addon + custom_design_addon,
    }
