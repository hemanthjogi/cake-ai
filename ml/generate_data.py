from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "cake_orders.csv"

FLAVORS = {
    "Chocolate": ("Chocolate Truffle", 720),
    "Red Velvet": ("Classic Red Velvet", 820),
    "Vanilla": ("Vanilla Berry", 650),
    "Butterscotch": ("Butterscotch Crunch", 680),
    "Black Forest": ("Black Forest Gateau", 780),
    "Strawberry": ("Strawberry Delight", 700),
    "Pineapple": ("Pineapple Fresh Cream", 620),
}
WEIGHTS = (0.5, 1.0, 1.5, 2.0, 3.0)
OCCASIONS = ("Birthday", "Anniversary", "Wedding", "Graduation", "Congratulations")
CUSTOMERS = (
    "Aarav", "Aanya", "Aditya", "Ananya", "Arjun", "Diya", "Ishaan", "Kavya",
    "Meera", "Neha", "Priya", "Rahul", "Rohan", "Saanvi", "Vihaan", "Zara",
    "Aditi", "Kabir", "Mira", "Reyansh", "Sara", "Dev", "Ira", "Nikhil",
    "Pooja", "Sameer", "Tara", "Yash", "Anika", "Kiran",
)
MESSAGES = {
    "Birthday": (
        "Happy {age} Birthday {name}",
        "Many happy returns, {name}!",
        "Happy Birthday {name} - have a sweet day!",
    ),
    "Anniversary": (
        "Happy {years} Anniversary {name} & {partner}",
        "Wishing you both a lifetime of love, {name} & {partner}",
        "Happy Anniversary to {name} and {partner}!",
    ),
    "Wedding": (
        "Best Wishes on Your Wedding",
        "Congratulations {name} & {partner}!",
        "A lifetime of love and happiness, {name} & {partner}",
    ),
    "Graduation": (
        "Congrats Graduate, {name}!",
        "The future is yours, {name}!",
        "Congratulations on your graduation {name}",
    ),
    "Congratulations": (
        "Congratulations {name} - you did it!",
        "So proud of you, {name}!",
        "Cheers to your wonderful achievement, {name}",
    ),
}


def _ordinal(number: int) -> str:
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def _message(rng: random.Random, occasion: str, name: str) -> str:
    template = rng.choice(MESSAGES[occasion])
    return template.format(
        name=name,
        partner=rng.choice(CUSTOMERS),
        age=_ordinal(rng.randint(1, 50)),
        years=_ordinal(rng.randint(1, 25)),
    )


def generate_orders(count: int = 500, *, today: date | None = None) -> pd.DataFrame:
    if count < 10:
        raise ValueError("Generate at least 10 orders so every occasion is represented.")
    today = today or date.today()
    rng = random.Random(20261123)
    customer_names = [rng.choice(CUSTOMERS) for _ in range(60)]
    orders: list[dict] = []

    for index in range(count):
        customer_index = index % 3 if index < 6 else rng.randrange(len(customer_names))
        customer_name = customer_names[customer_index]
        occasion = (
            "Birthday" if index % 2 == 0 else "Anniversary"
        ) if index < 6 else rng.choice(OCCASIONS)
        flavor = rng.choice(tuple(FLAVORS))
        cake_name, base_price = FLAVORS[flavor]
        weight = rng.choice(WEIGHTS)
        weight_factor = weight + 0.12 * max(weight - 1, 0)
        price = int(round(base_price * weight_factor / 10) * 10)
        order_date = today - timedelta(days=363 if index < 6 else rng.randint(0, 425))
        orders.append(
            {
                "order_id": f"ORD-{index + 1:04d}",
                "customer_id": f"CUST-{customer_index + 1:03d}",
                "customer_name": customer_name,
                "phone_or_email": f"customer{customer_index + 1:03d}@example.test",
                "cake_id": f"CAKE-{list(FLAVORS).index(flavor) + 1:02d}-{WEIGHTS.index(weight) + 1:02d}",
                "cake_name": cake_name,
                "flavor": flavor,
                "weight_kg": weight,
                "price_inr": price,
                "occasion": occasion,
                "cake_message": _message(rng, occasion, customer_name),
                "order_date": order_date.isoformat(),
                "rating": rng.choices((1, 2, 3, 4, 5), weights=(2, 4, 12, 38, 44))[0],
            }
        )

    by_customer: dict[str, list[dict]] = {}
    for order in orders:
        by_customer.setdefault(order["customer_id"], []).append(order)
    for customer_orders in by_customer.values():
        customer_orders.sort(key=lambda item: item["order_date"])
        last_order_date: date | None = None
        for past_orders_count, order in enumerate(customer_orders):
            current_order_date = date.fromisoformat(order["order_date"])
            days_since_last_order = (
                rng.randint(120, 420)
                if last_order_date is None
                else max(1, (current_order_date - last_order_date).days)
            )
            order["past_orders_count"] = past_orders_count
            order["days_since_last_order"] = days_since_last_order
            reorder_probability = min(
                0.92,
                max(
                    0.05,
                    0.18
                    + 0.12 * past_orders_count
                    + 0.075 * order["rating"]
                    - days_since_last_order / 1500
                    - order["price_inr"] / 25000,
                ),
            )
            order["will_reorder"] = int(rng.random() < reorder_probability)
            last_order_date = current_order_date

    return pd.DataFrame(orders)


def main() -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    orders = generate_orders()
    orders.to_csv(DATA_PATH, index=False)
    print(f"Generated {len(orders)} synthetic orders: {DATA_PATH}")
    print(f"Orders dated exactly 363 days ago: {(orders['order_date'] == (date.today() - timedelta(days=363)).isoformat()).sum()}")


if __name__ == "__main__":
    main()
