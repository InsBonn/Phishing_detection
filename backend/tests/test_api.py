"""Тесты HTTP-контракта сервиса PhishNet."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.features import FEATURE_NAMES
from backend.service import DetectorService

_DIRECTIONS = {"increases_phishing_risk", "decreases_phishing_risk"}


def test_openapi_metadata(client: TestClient) -> None:
    """Проверяет заголовок, версию и наличие всех маршрутов в OpenAPI."""
    response = client.get("/openapi.json")
    assert response.status_code == 200, response.text
    spec = response.json()
    assert spec["info"]["title"] == "PhishNet"
    assert spec["info"]["version"] == "1.0.0"
    for path in ("/health", "/status", "/check", "/batch"):
        assert path in spec["paths"], f"Маршрут {path} отсутствует в OpenAPI."
    assert client.get("/docs").status_code == 200


def test_health_ok(client: TestClient) -> None:
    """Проверяет, что при загруженной модели health сообщает готовность."""
    response = client.get("/health")
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ok", "ready": True, "model_loaded": True}


def test_status_reports_model_metadata(client: TestClient) -> None:
    """Проверяет сводку модели, лимиты и счётчики в статусе."""
    response = client.get("/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["ready"] is True
    assert body["model_loaded"] is True
    assert body["load_error"] is None
    assert body["model_name"]
    assert body["model_version"]
    assert body["trained_at"]
    assert body["feature_count"] == len(FEATURE_NAMES)
    assert 0.0 <= body["threshold"] <= 1.0
    assert body["dataset_rows"] > 0
    assert body["label_distribution"]
    assert body["limits"] == {
        "max_email_chars": 200_000,
        "max_batch_size": 500,
        "default_top_k": 5,
        "max_pdf_bytes": 10 * 1024 * 1024,
        "max_pdf_files": 10,
        "max_pdf_pages": 20,
        "max_file_bytes": 10 * 1024 * 1024,
        "max_files": 10,
        "max_image_pixels": 25_000_000,
        "max_docx_uncompressed_bytes": 50 * 1024 * 1024,
        "max_csv_rows": 500,
        "max_qr_payload_chars": 4096,
    }
    assert body["counters"]["requests_total"] >= 1
    assert body["uptime_seconds"] >= 0.0


@pytest.mark.parametrize("sample_name", ["safe", "phishing"])
def test_check_by_features(
    client: TestClient,
    samples: dict[str, Any],
    sample_name: str,
) -> None:
    """Проверяет уверенный реальный пример каждого класса через /check."""
    sample = samples[sample_name]
    response = client.post(
        "/check",
        json={"features": sample.features, "top_k": 4},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["verdict"] == sample_name
    assert body["is_phishing"] is sample.is_phishing
    score = body["score"]
    assert 0.0 <= score <= 1.0
    assert 0.0 <= body["threshold"] <= 1.0
    expected_confidence = score if body["is_phishing"] else 1.0 - score
    assert body["confidence"] == pytest.approx(expected_confidence)
    assert body["confidence"] == pytest.approx(sample.confidence, abs=1e-9)
    assert body["model_version"]
    assert body["warnings"] == []

    explanations = body["explanations"]
    assert len(explanations) == 4
    assert len({item["name"] for item in explanations}) == 4
    assert all(item["name"] in FEATURE_NAMES for item in explanations)
    magnitudes = [abs(item["contribution"]) for item in explanations]
    assert magnitudes == sorted(magnitudes, reverse=True)
    for item in explanations:
        assert item["direction"] in _DIRECTIONS
        assert item["baseline"] >= 0.0
        expected_direction = (
            "increases_phishing_risk"
            if item["contribution"] > 0.0
            else "decreases_phishing_risk"
        )
        assert item["direction"] == expected_direction


def test_check_by_email_text(client: TestClient) -> None:
    """Проверяет разбор сырого текста письма и ответ без объяснений."""
    raw = (
        "From: security@example.com\n"
        "Subject: Account verification required\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "Dear customer,\n\n"
        "URGENT! Your account will be suspended. Verify your password and "
        "credentials immediately at http://example.com/verify?token=123 "
        "or lose access.\n"
    )
    response = client.post(
        "/check",
        json={"email_text": raw, "include_explanation": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict"] in {"safe", "phishing"}
    assert body["is_phishing"] is (body["verdict"] == "phishing")
    assert 0.0 <= body["score"] <= 1.0
    assert body["confidence"] == pytest.approx(
        body["score"] if body["is_phishing"] else 1.0 - body["score"]
    )
    assert 0.0 <= body["threshold"] <= 1.0
    assert body["model_version"]
    assert body["explanations"] == []
    assert body["warnings"] == []


def test_check_html_email_reports_warning(client: TestClient) -> None:
    """Проверяет предупреждение об очистке HTML-письма."""
    raw = (
        "Subject: Payment problem\n"
        "Content-Type: text/html; charset=utf-8\n\n"
        "<html><body><p>Your payment failed.</p>"
        '<p><a href="http://evil.example/login">Verify now</a></p>'
        "</body></html>"
    )
    response = client.post(
        "/check",
        json={"email_text": raw, "include_explanation": False},
    )
    assert response.status_code == 200, response.text
    warnings = response.json()["warnings"]
    assert any("HTML" in warning for warning in warnings)


def test_batch(client: TestClient, samples: dict[str, Any]) -> None:
    """Проверяет пакетную проверку и агрегированные счётчики."""
    safe = samples["safe"]
    phishing = samples["phishing"]
    response = client.post(
        "/batch",
        json={
            "items": [
                {"features": safe.features},
                {"features": phishing.features, "top_k": 3},
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["phishing_count"] == 1
    assert body["safe_count"] == 1
    assert body["elapsed_ms"] >= 0.0
    verdicts = [result["verdict"] for result in body["results"]]
    assert verdicts == ["safe", "phishing"]
    assert len(body["results"][0]["explanations"]) == 5
    assert len(body["results"][1]["explanations"]) == 3


def test_check_rejects_both_sources(
    client: TestClient,
    samples: dict[str, Any],
) -> None:
    """Проверяет 422 при одновременной передаче features и email_text."""
    response = client.post(
        "/check",
        json={
            "features": samples["safe"].features,
            "email_text": "Текст письма",
        },
    )
    assert response.status_code == 422, response.text
    assert "ровно одно" in response.text


def test_check_rejects_no_source(client: TestClient) -> None:
    """Проверяет 422 при отсутствии обоих источников данных."""
    response = client.post("/check", json={})
    assert response.status_code == 422, response.text
    assert "ровно одно" in response.text


def test_check_rejects_invalid_features(
    client: TestClient,
    samples: dict[str, Any],
) -> None:
    """Проверяет 422 для неизвестных, отсутствующих, NaN и отрицательных признаков."""
    valid = samples["safe"].features
    invalid_cases: dict[str, dict[str, float]] = {
        "unknown": {**valid, "unknown_feature": 1.0},
        "missing": {
            name: value for name, value in valid.items() if name != "char_count"
        },
        "nan": {**valid, "char_count": float("nan")},
        "infinite": {**valid, "char_count": float("inf")},
        "negative": {**valid, "char_count": -1.0},
        "ratio_out_of_range": {**valid, "digit_ratio": 1.5},
    }
    for case, features in invalid_cases.items():
        # httpx запрещает NaN/Infinity в json=, поэтому отправляем сырое тело.
        payload = json.dumps({"features": features}, allow_nan=True)
        response = client.post(
            "/check",
            content=payload,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422, f"{case}: {response.text}"
        assert response.json()["code"] == "invalid_features", case


def test_check_rejects_oversized_email(client: TestClient) -> None:
    """Проверяет 413 при превышении лимита длины письма."""
    response = client.post(
        "/check",
        json={"email_text": "a" * 200_001, "include_explanation": False},
    )
    assert response.status_code == 413, response.text
    body = response.json()
    assert body["code"] == "email_too_large"
    assert "200000" in body["detail"]


def test_batch_rejects_oversized_batch(
    client: TestClient,
    samples: dict[str, Any],
) -> None:
    """Проверяет 422 при превышении настроенного размера пакета."""
    items = [
        {"features": samples["safe"].features, "include_explanation": False}
        for _ in range(501)
    ]
    response = client.post("/batch", json={"items": items})
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_request"
    assert "500" in body["detail"]


def test_batch_reports_failing_item_index(
    client: TestClient,
    samples: dict[str, Any],
) -> None:
    """Проверяет fail-fast и индекс проблемного элемента пакета."""
    valid = samples["safe"].features
    invalid = {**valid, "char_count": -1.0}
    response = client.post(
        "/batch",
        json={
            "items": [
                {"features": valid, "include_explanation": False},
                {"features": invalid, "include_explanation": False},
            ]
        },
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_features"
    assert "items[1]" in body["detail"]


def test_degraded_health_and_status(degraded_client: TestClient) -> None:
    """Проверяет 200 для health/status при незагруженной модели."""
    health = degraded_client.get("/health")
    assert health.status_code == 200, health.text
    assert health.json() == {
        "status": "degraded",
        "ready": False,
        "model_loaded": False,
    }

    status = degraded_client.get("/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["status"] == "degraded"
    assert body["ready"] is False
    assert body["model_loaded"] is False
    assert body["load_error"]
    assert body["model_name"] is None
    assert body["threshold"] is None
    assert body["feature_count"] is None


def test_degraded_predictions_return_503(degraded_client: TestClient) -> None:
    """Проверяет 503 для проверок при незагруженной модели."""
    features = {name: 0.0 for name in FEATURE_NAMES}
    check = degraded_client.post("/check", json={"features": features})
    assert check.status_code == 503, check.text
    assert check.json()["code"] == "model_unavailable"

    batch = degraded_client.post("/batch", json={"items": [{"features": features}]})
    assert batch.status_code == 503, batch.text
    assert batch.json()["code"] == "model_unavailable"


def test_from_settings_missing_artifact_degrades(tmp_path: Path) -> None:
    """Проверяет переход в деградированный режим при отсутствии файла модели."""
    missing = tmp_path / "missing.joblib"
    service = DetectorService.from_settings(Settings(model_path=missing))
    assert service.ready is False
    status = service.status()
    assert status.ready is False
    assert status.load_error is not None
    assert "Не удалось загрузить модель" in status.load_error
