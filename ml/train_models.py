from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.ml_features import DATA_PATH, MODEL_DIR, train_models  # noqa: E402


def main() -> None:
    metrics = train_models(DATA_PATH, MODEL_DIR)
    print(f"Saved ML artifacts to {MODEL_DIR}")
    for model_name, scores in metrics.items():
        print(
            f"{model_name.title()} model — "
            f"accuracy: {scores['accuracy']:.3f}, F1 (macro): {scores['f1_macro']:.3f}"
        )


if __name__ == "__main__":
    main()
