import csv
import io
import math
import random
from typing import Dict, List


def _make_iris_like_csv() -> bytes:
    rng = random.Random(42)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["sepal_length", "sepal_width", "petal_length", "petal_width", "species"])

    centers = {
        "setosa": (5.0, 3.4, 1.5, 0.25),
        "versicolor": (5.9, 2.8, 4.3, 1.3),
        "virginica": (6.6, 3.0, 5.5, 2.0),
    }
    for label, (sl, sw, pl, pw) in centers.items():
        for _ in range(50):
            writer.writerow([
                round(sl + rng.gauss(0, 0.48), 2),
                round(sw + rng.gauss(0, 0.38), 2),
                round(pl + rng.gauss(0, 0.58), 2),
                round(pw + rng.gauss(0, 0.35), 2),
                label,
            ])
    return buf.getvalue().encode("utf-8")


def _make_noisy_churn_csv() -> bytes:
    """Dataset volontairement bruite pour tester le declenchement d'alertes sous seuil."""
    rng = random.Random(7)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["tenure_months", "monthly_fee", "support_tickets", "usage_score", "churn"])

    for _ in range(140):
        tenure = round(rng.uniform(1, 60), 1)
        fee = round(rng.uniform(15, 120), 2)
        tickets = rng.randint(0, 8)
        usage = round(rng.uniform(10, 100), 1)
        # Signal faible + fort bruit : les modeles simples restent autour de 0.55 - 0.70
        logit = 0.015 * fee + 0.18 * tickets - 0.02 * tenure - 0.8 + rng.gauss(0, 1.9)
        prob = 1.0 / (1.0 + math.exp(-logit))
        churn = 1 if rng.random() < prob else 0
        writer.writerow([tenure, fee, tickets, usage, churn])
    return buf.getvalue().encode("utf-8")


def _make_housing_regression_csv() -> bytes:
    rng = random.Random(123)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["surface_m2", "rooms", "distance_km", "building_age", "price_keur"])

    for _ in range(150):
        surface = round(rng.uniform(22, 145), 1)
        rooms = max(1, min(6, int(surface / 24) + rng.choice([-1, 0, 0, 1])))
        dist = round(rng.uniform(0.5, 25.0), 1)
        age = rng.randint(0, 70)
        price = 45.0 + 4.8 * surface + 18.0 * rooms - 6.5 * dist - 0.7 * age + rng.gauss(0, 22.0)
        writer.writerow([surface, rooms, dist, age, round(max(60.0, price), 1)])
    return buf.getvalue().encode("utf-8")


def get_sample_datasets() -> List[Dict]:
    return [
        {
            "name": "iris_benchmark",
            "description": "Classification multi-classes (3 especes, 150 observations).",
            "task_type": "classification",
            "target_column": "species",
            "content": _make_iris_like_csv(),
        },
        {
            "name": "telecom_churn_noisy",
            "description": "Classification binaire bruitee utile pour verifier les alertes de sous-performance.",
            "task_type": "classification",
            "target_column": "churn",
            "content": _make_noisy_churn_csv(),
        },
        {
            "name": "paris_housing_prices",
            "description": "Regression sur prix immobiliers a partir de 4 variables numeriques.",
            "task_type": "regression",
            "target_column": "price_keur",
            "content": _make_housing_regression_csv(),
        },
    ]
