"""Общие фикстуры тестов HTTP API."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.config import Settings
from backend.features import FEATURE_NAMES, LABEL_COLUMN, POSITIVE_LABEL
from backend.service import DetectorService

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_PATH = PROJECT_ROOT / "models" / "phishing_model.joblib"
DATASET_PATH = PROJECT_ROOT / "data" / "processed" / "emails_features.csv"
MIN_SAMPLE_CONFIDENCE = 0.8


@dataclass(frozen=True)
class SelectedEmail:
    """Реальное письмо датасета с уверенным корректным прогнозом модели."""

    features: dict[str, float]
    confidence: float
    is_phishing: bool


@pytest.fixture(scope="session")
def artifact_path() -> Path:
    """Проверяет наличие производственного артефакта модели."""
    if not ARTIFACT_PATH.is_file():
        pytest.fail(
            "Артефакт модели не найден: "
            f"{ARTIFACT_PATH}. Сначала обучите модель командой "
            "`python -m backend.ml.train`; тесты API намеренно не пропускаются."
        )
    return ARTIFACT_PATH


@pytest.fixture(scope="session")
def dataset_path() -> Path:
    """Проверяет наличие CSV с признаками."""
    if not DATASET_PATH.is_file():
        pytest.fail(f"Датасет признаков не найден: {DATASET_PATH}.")
    return DATASET_PATH


@pytest.fixture(scope="session")
def settings(artifact_path: Path) -> Settings:
    """Настройки сервиса, указывающие на реальный артефакт модели."""
    return Settings(model_path=artifact_path)


@pytest.fixture(scope="session")
def service(settings: Settings) -> DetectorService:
    """Загруженный сервис с производственной моделью."""
    loaded = DetectorService.from_settings(settings)
    if not loaded.ready:
        pytest.fail(f"Модель не загрузилась: {loaded.status().load_error}")
    return loaded


@pytest.fixture(scope="session")
def dataset(dataset_path: Path) -> pd.DataFrame:
    """Датасет признаков, используемый для выбора реальных примеров."""
    return pd.read_csv(dataset_path)


@pytest.fixture(scope="session")
def samples(
    service: DetectorService,
    dataset: pd.DataFrame,
) -> dict[str, SelectedEmail]:
    """Выбирает по одному уверенному и корректному письму каждого класса."""
    bundle = service.bundle
    if bundle is None:
        pytest.fail("Внутренняя ошибка фикстуры: модель не загружена.")

    rows: list[dict[str, float]] = []
    labels: list[bool] = []
    for _, row in dataset.iterrows():
        rows.append({name: float(row[name]) for name in FEATURE_NAMES})
        labels.append(row[LABEL_COLUMN] == POSITIVE_LABEL)
    predictions = bundle.check_many(rows, explain=False)

    best: dict[str, SelectedEmail | None] = {"safe": None, "phishing": None}
    for features, expected_phishing, prediction in zip(rows, labels, predictions):
        if prediction.is_phishing != expected_phishing:
            continue
        confidence = (
            prediction.probability if expected_phishing else 1.0 - prediction.probability
        )
        key = "phishing" if expected_phishing else "safe"
        current = best[key]
        if current is None or confidence > current.confidence:
            best[key] = SelectedEmail(
                features=features,
                confidence=confidence,
                is_phishing=expected_phishing,
            )

    missing = [name for name, value in best.items() if value is None]
    if missing:
        pytest.fail(
            "Не удалось найти корректно классифицированные письма классов: "
            f"{', '.join(missing)}."
        )
    weak = [name for name, value in best.items() if value.confidence < MIN_SAMPLE_CONFIDENCE]
    if weak:
        pytest.fail(
            "Модель не даёт уверенных прогнозов для классов: "
            f"{', '.join(weak)} (порог уверенности {MIN_SAMPLE_CONFIDENCE})."
        )
    return {name: value for name, value in best.items() if value is not None}


@pytest.fixture(scope="session")
def client(settings: Settings) -> Iterator[TestClient]:
    """Тестовый клиент с запущенным lifespan и реальной загрузкой модели."""
    application = create_app(settings=settings)
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture()
def degraded_client(settings: Settings) -> Iterator[TestClient]:
    """Клиент сервиса без загруженной модели."""
    degraded = DetectorService(
        None,
        settings,
        load_error="Артефакт модели отсутствует в тестовом окружении.",
    )
    application = create_app(settings=settings, service=degraded)
    with TestClient(application) as test_client:
        yield test_client
