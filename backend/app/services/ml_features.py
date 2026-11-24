from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics.pairwise import cosine_similarity


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ML_DIR = PROJECT_ROOT / "ml"
DATA_PATH = ML_DIR / "data" / "cake_orders.csv"
MODEL_DIR = ML_DIR / "models"
RECOMMENDER_PATH = MODEL_DIR / "recommender.joblib"
OCCASION_PATH = MODEL_DIR / "occasion_clf.joblib"
REORDER_PATH = MODEL_DIR / "reorder_clf.joblib"
RECOMMENDER_NUMERIC = ("weight_kg", "price_inr", "rating")
REORDER_FEATURES = ("past_orders_count", "days_since_last_order", "price_inr", "rating")


def train_models(data_path: Path = DATA_PATH, model_dir: Path = MODEL_DIR) -> dict[str, dict[str, float]]:
    data = pd.read_csv(data_path)
    if data.empty:
        raise ValueError(f"Training dataset is empty: {data_path}")

    occasion_x_train, occasion_x_test, occasion_y_train, occasion_y_test = train_test_split(
        data["cake_message"].fillna("").astype(str),
        data["occasion"].astype(str),
        test_size=0.2,
        random_state=42,
        stratify=data["occasion"],
    )
    occasion_model = LogisticRegression(max_iter=1000, random_state=42)
    occasion_vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
    occasion_train_matrix = occasion_vectorizer.fit_transform(occasion_x_train)
    occasion_model.fit(occasion_train_matrix, occasion_y_train)
    occasion_predictions = occasion_model.predict(occasion_vectorizer.transform(occasion_x_test))

    reorder_x_train, reorder_x_test, reorder_y_train, reorder_y_test = train_test_split(
        data[list(REORDER_FEATURES)],
        data["will_reorder"].astype(int),
        test_size=0.2,
        random_state=42,
        stratify=data["will_reorder"],
    )
    reorder_model = RandomForestClassifier(
        n_estimators=250,
        min_samples_leaf=2,
        class_weight="balanced",
        random_state=42,
    )
    reorder_model.fit(reorder_x_train, reorder_y_train)
    reorder_predictions = reorder_model.predict(reorder_x_test)

    occasion_metrics = {
        "accuracy": float(accuracy_score(occasion_y_test, occasion_predictions)),
        "f1_macro": float(f1_score(occasion_y_test, occasion_predictions, average="macro", zero_division=0)),
    }
    reorder_metrics = {
        "accuracy": float(accuracy_score(reorder_y_test, reorder_predictions)),
        "f1_macro": float(f1_score(reorder_y_test, reorder_predictions, average="macro", zero_division=0)),
    }

    catalog = (
        data.groupby(["cake_id", "cake_name", "flavor", "weight_kg"], as_index=False)
        .agg(price_inr=("price_inr", "mean"), rating=("rating", "mean"), occasion=("occasion", lambda values: values.mode().iloc[0]))
        .sort_values(["cake_id", "weight_kg"])
        .reset_index(drop=True)
    )
    recommender_vectorizer = TfidfVectorizer(ngram_range=(1, 2))
    catalog_text = (
        catalog["flavor"].astype(str)
        + " "
        + catalog["occasion"].astype(str)
        + " "
        + catalog["cake_name"].astype(str)
    )
    text_matrix = recommender_vectorizer.fit_transform(catalog_text)
    scaler = StandardScaler()
    numeric_matrix = scaler.fit_transform(catalog[list(RECOMMENDER_NUMERIC)])
    catalog_matrix = hstack([text_matrix, csr_matrix(numeric_matrix)], format="csr")

    preferences: dict[str, dict[str, str]] = {}
    for customer_id, customer_orders in data.groupby("customer_id"):
        preferences[str(customer_id)] = {
            "flavor": str(customer_orders["flavor"].mode().iloc[0]),
            "occasion": str(customer_orders["occasion"].mode().iloc[0]),
        }

    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "catalog": catalog,
            "vectorizer": recommender_vectorizer,
            "scaler": scaler,
            "matrix": catalog_matrix,
            "preferences": preferences,
        },
        model_dir / "recommender.joblib",
    )
    joblib.dump(
        {"vectorizer": occasion_vectorizer, "model": occasion_model},
        model_dir / "occasion_clf.joblib",
    )
    joblib.dump({"model": reorder_model, "features": REORDER_FEATURES}, model_dir / "reorder_clf.joblib")
    _load_models.cache_clear()
    return {"occasion": occasion_metrics, "reorder": reorder_metrics}


@lru_cache(maxsize=1)
def _load_models() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    paths = (RECOMMENDER_PATH, OCCASION_PATH, REORDER_PATH)
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "ML artifacts are missing. Run ml/generate_data.py and ml/train_models.py first: "
            + ", ".join(missing)
        )
    return (
        joblib.load(RECOMMENDER_PATH),
        joblib.load(OCCASION_PATH),
        joblib.load(REORDER_PATH),
    )


def recommend_cakes(
    flavor: str | None = None,
    occasion: str | None = None,
    max_budget: float | None = None,
    customer_id: str | None = None,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    recommender, _, _ = _load_models()
    catalog: pd.DataFrame = recommender["catalog"]
    eligible = catalog.copy()
    if flavor:
        eligible = eligible[eligible["flavor"].str.casefold() == flavor.strip().casefold()]
    if max_budget is not None:
        eligible = eligible[eligible["price_inr"] <= max_budget]
    if eligible.empty:
        return []

    preference = recommender["preferences"].get(customer_id or "", {})
    query_flavor = flavor or preference.get("flavor", "")
    query_occasion = occasion or preference.get("occasion", "")
    query_text = f"{query_flavor} {query_occasion}".strip()
    vectorizer: TfidfVectorizer = recommender["vectorizer"]
    text_vector = vectorizer.transform([query_text])
    budget_reference = max_budget if max_budget is not None else float(eligible["price_inr"].median())
    numeric_query = pd.DataFrame(
        [[float(eligible["weight_kg"].median()), budget_reference, float(eligible["rating"].median())]],
        columns=RECOMMENDER_NUMERIC,
    )
    query_vector = hstack(
        [text_vector, csr_matrix(recommender["scaler"].transform(numeric_query))],
        format="csr",
    )
    eligible_indices = eligible.index.to_numpy()
    similarity = cosine_similarity(
        query_vector,
        recommender["matrix"][eligible_indices],
    )[0]
    eligible["similarity_score"] = similarity
    if occasion:
        eligible["similarity_score"] += (
            eligible["occasion"].str.casefold().eq(occasion.strip().casefold()).to_numpy(dtype=float) * 0.15
        )
    if preference and not flavor:
        eligible["similarity_score"] += (
            eligible["flavor"].eq(preference.get("flavor")).to_numpy(dtype=float) * 0.08
        )
    eligible["similarity_score"] = eligible["similarity_score"].clip(0, 1)
    eligible = eligible.sort_values(
        ["similarity_score", "rating", "price_inr"],
        ascending=[False, False, True],
    ).head(max(0, min(top_k, 3)))
    return [
        {
            "cake_id": str(row.cake_id),
            "cake_name": str(row.cake_name),
            "flavor": str(row.flavor),
            "occasion": occasion or str(row.occasion),
            "weight_kg": float(row.weight_kg),
            "price_inr": round(float(row.price_inr), 2),
            "rating": round(float(row.rating), 2),
            "similarity_score": round(float(row.similarity_score), 4),
        }
        for row in eligible.itertuples(index=False)
    ]


def predict_occasion(cake_message: str) -> tuple[str, float]:
    _, classifier, _ = _load_models()
    vector = classifier["vectorizer"].transform([cake_message])
    probabilities = classifier["model"].predict_proba(vector)[0]
    best_index = int(np.argmax(probabilities))
    return str(classifier["model"].classes_[best_index]), float(probabilities[best_index])


def predict_reorder_probability(features: dict[str, float]) -> float:
    _, _, predictor = _load_models()
    model: RandomForestClassifier = predictor["model"]
    values = pd.DataFrame(
        [[features[name] for name in predictor["features"]]],
        columns=predictor["features"],
    )
    probabilities = model.predict_proba(values)[0]
    class_index = list(model.classes_).index(1)
    return float(probabilities[class_index])
