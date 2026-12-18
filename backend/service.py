"""Сервисный слой: загрузка модели, инференс, счётчики и статус."""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from backend import errors, pdf_parser
from backend.config import Settings
from backend.email_parser import EmailTooLarge as ParserEmailTooLarge
from backend.email_parser import parse_email_text
from backend.features import (
    FEATURE_NAMES,
    FeatureError,
    FeatureExtractionUnavailable as CoreFeatureExtractionUnavailable,
    features_from_text,
    validate_features,
)
from backend.model_store import FeatureContractError, ModelBundle, ModelLoadError, Prediction
from backend.schemas import (
    BatchResponse,
    CheckRequest,
    CheckResponse,
    FeatureContributionOut,
    HealthResponse,
    PdfBatchResponse,
    PdfDocumentResult,
    RequestCounters,
    ServiceLimits,
    StatusResponse,
)

_HTML_MARKERS = ("<html", "<body", "<div", "<p>", "<br", "<table")


@dataclass
class _Counters:
    """Изменяемые счётчики под общей блокировкой."""

    requests_total: int = 0
    checks_total: int = 0
    batch_requests_total: int = 0
    pdf_requests_total: int = 0
    pdf_documents_total: int = 0
    items_scored_total: int = 0
    errors_total: int = 0


class DetectorService:
    """Держит загруженную модель и обслуживает запросы проверки."""

    def __init__(
        self,
        bundle: ModelBundle | None,
        settings: Settings,
        *,
        load_error: str | None = None,
    ) -> None:
        self._settings = settings
        if bundle is not None and tuple(bundle.feature_names) != FEATURE_NAMES:
            load_error = (
                "Контракт признаков модели не совпадает с ожидаемым: "
                f"получено {len(bundle.feature_names)} признаков вместо {len(FEATURE_NAMES)}."
            )
            bundle = None
        self._bundle = bundle
        self._load_error = load_error if bundle is None else None
        if bundle is None and self._load_error is None:
            self._load_error = "Модель не загружена."
        self._counters = _Counters()
        self._lock = threading.Lock()
        self._started_monotonic = time.monotonic()
        self._started_at = datetime.now(timezone.utc).isoformat()

    @classmethod
    def from_settings(cls, settings: Settings) -> "DetectorService":
        """Загружает модель; при ошибке возвращает сервис в деградированном режиме."""
        try:
            bundle = ModelBundle.load(settings.model_path)
        except (ModelLoadError, FeatureContractError) as exc:
            return cls(None, settings, load_error=f"Не удалось загрузить модель: {exc}")
        return cls(bundle, settings)

    @property
    def settings(self) -> Settings:
        """Действующие настройки сервиса."""
        return self._settings

    @property
    def bundle(self) -> ModelBundle | None:
        """Загруженный пакет модели или None в деградированном режиме."""
        return self._bundle

    @property
    def ready(self) -> bool:
        """Готов ли сервис обрабатывать запросы."""
        return self._bundle is not None

    def record_request(self) -> None:
        """Учитывает входящий HTTP-запрос."""
        with self._lock:
            self._counters.requests_total += 1

    def health(self) -> HealthResponse:
        """Возвращает состояние жизнеспособности без обращения к диску."""
        ready = self.ready
        return HealthResponse(
            status="ok" if ready else "degraded",
            ready=ready,
            model_loaded=ready,
        )

    def status(self) -> StatusResponse:
        """Возвращает диагностический статус и метаданные модели."""
        bundle = self._bundle
        metadata = bundle.metadata if bundle is not None else {}
        with self._lock:
            counters = RequestCounters(
                requests_total=self._counters.requests_total,
                checks_total=self._counters.checks_total,
                batch_requests_total=self._counters.batch_requests_total,
                pdf_requests_total=self._counters.pdf_requests_total,
                pdf_documents_total=self._counters.pdf_documents_total,
                items_scored_total=self._counters.items_scored_total,
                errors_total=self._counters.errors_total,
            )
        distribution_raw = metadata.get("label_distribution")
        label_distribution: dict[str, int] | None = None
        if isinstance(distribution_raw, Mapping):
            label_distribution = {
                str(label): int(count)
                for label, count in distribution_raw.items()
                if isinstance(count, (int, float))
            }
        return StatusResponse(
            status="ok" if self.ready else "degraded",
            ready=self.ready,
            model_loaded=self.ready,
            model_path=str(self._settings.model_path),
            model_name=self._metadata_str(metadata, "model_name"),
            model_version=self._metadata_str(metadata, "model_version"),
            threshold=bundle.threshold if bundle is not None else None,
            feature_count=self._metadata_int(metadata, "feature_count"),
            trained_at=self._metadata_str(metadata, "trained_at"),
            dataset_sha256=self._metadata_str(metadata, "dataset_sha256"),
            dataset_rows=self._metadata_int(metadata, "dataset_rows"),
            label_distribution=label_distribution,
            sklearn_version=self._metadata_str(metadata, "sklearn_version"),
            python_version=self._metadata_str(metadata, "python_version"),
            uptime_seconds=time.monotonic() - self._started_monotonic,
            started_at=self._started_at,
            limits=ServiceLimits(
                max_email_chars=self._settings.max_email_chars,
                max_batch_size=self._settings.max_batch_size,
                default_top_k=self._settings.top_k,
                max_pdf_bytes=self._settings.max_pdf_bytes,
                max_pdf_files=self._settings.max_pdf_files,
                max_pdf_pages=self._settings.max_pdf_pages,
            ),
            counters=counters,
            load_error=self._load_error,
        )

    def check(self, request: CheckRequest) -> CheckResponse:
        """Проверяет одно письмо и возвращает ответ API."""
        with self._lock:
            self._counters.checks_total += 1
        try:
            bundle = self._require_bundle()
            features, warnings = self._resolve_features(request)
            top_k = (
                request.top_k
                if "top_k" in request.model_fields_set
                else self._settings.top_k
            )
            prediction = self._predict(
                bundle,
                features,
                include_explanation=request.include_explanation,
                top_k=top_k,
            )
            return self._to_response(bundle, prediction, warnings)
        except errors.DomainError:
            self._increment_errors()
            raise

    def check_many(self, items: Sequence[CheckRequest]) -> BatchResponse:
        """Проверяет пакет писем; при первой ошибке сообщает индекс элемента."""
        started = time.perf_counter()
        with self._lock:
            self._counters.batch_requests_total += 1
        try:
            if not items:
                raise errors.InvalidRequest("Список items не должен быть пустым.")
            if len(items) > self._settings.max_batch_size:
                raise errors.InvalidRequest(
                    "Размер пакета "
                    f"{len(items)} превышает лимит {self._settings.max_batch_size}."
                )
            bundle = self._require_bundle()
            results: list[CheckResponse] = []
            for index, item in enumerate(items):
                try:
                    features, warnings = self._resolve_features(item)
                    top_k = (
                        item.top_k
                        if "top_k" in item.model_fields_set
                        else self._settings.top_k
                    )
                    prediction = self._predict(
                        bundle,
                        features,
                        include_explanation=item.include_explanation,
                        top_k=top_k,
                    )
                    results.append(self._to_response(bundle, prediction, warnings))
                except errors.DomainError as exc:
                    raise self._indexed_error(exc, index) from exc
                with self._lock:
                    self._counters.items_scored_total += 1
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            phishing_count = sum(1 for result in results if result.is_phishing)
            return BatchResponse(
                results=results,
                total=len(results),
                phishing_count=phishing_count,
                safe_count=len(results) - phishing_count,
                elapsed_ms=elapsed_ms,
            )
        except errors.DomainError:
            self._increment_errors()
            raise

    def check_pdfs(
        self,
        documents: Sequence[tuple[str, bytes]],
        *,
        include_explanation: bool = True,
        top_k: int | None = None,
        force_ocr: bool = False,
    ) -> PdfBatchResponse:
        """Распознаёт текст PDF (текстовый слой или OCR) и классифицирует его."""
        started = time.perf_counter()
        with self._lock:
            self._counters.pdf_requests_total += 1
        try:
            if not documents:
                raise errors.InvalidRequest("Нужно передать хотя бы один PDF-файл.")
            if len(documents) > self._settings.max_pdf_files:
                raise errors.TooManyPdfFiles(
                    f"Передано {len(documents)} PDF-файлов, "
                    f"допустимо не больше {self._settings.max_pdf_files}."
                )
            resolved_top_k = self._resolve_top_k(top_k)
            bundle = self._require_bundle()
            results: list[PdfDocumentResult] = []
            for filename, data in documents:
                results.append(
                    self._score_pdf(
                        bundle,
                        filename,
                        data,
                        include_explanation=include_explanation,
                        top_k=resolved_top_k,
                        force_ocr=force_ocr,
                    )
                )
                with self._lock:
                    self._counters.items_scored_total += 1
                    self._counters.pdf_documents_total += 1
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            phishing_count = sum(1 for item in results if item.result.is_phishing)
            return PdfBatchResponse(
                results=results,
                total=len(results),
                phishing_count=phishing_count,
                safe_count=len(results) - phishing_count,
                elapsed_ms=elapsed_ms,
            )
        except errors.DomainError:
            self._increment_errors()
            raise

    def _score_pdf(
        self,
        bundle: ModelBundle,
        filename: str,
        data: bytes,
        *,
        include_explanation: bool,
        top_k: int,
        force_ocr: bool,
    ) -> PdfDocumentResult:
        """Распознаёт один PDF и возвращает результат классификации текста."""
        if len(data) > self._settings.max_pdf_bytes:
            raise errors.PdfTooLarge(
                f"Файл {filename} размером {len(data)} байт превышает лимит "
                f"{self._settings.max_pdf_bytes}."
            )
        try:
            extracted = pdf_parser.extract_text(
                data,
                max_pages=self._settings.max_pdf_pages,
                max_chars=self._settings.max_email_chars,
                dpi=self._settings.pdf_ocr_dpi,
                force_ocr=force_ocr or self._settings.force_pdf_ocr,
                language=self._settings.ocr_language,
                timeout=self._settings.ocr_timeout,
                tesseract_cmd=self._settings.tesseract_cmd,
            )
        except pdf_parser.OcrUnavailable as exc:
            raise errors.OcrUnavailable(f"OCR недоступен: {exc}") from exc
        except pdf_parser.PdfSupportUnavailable as exc:
            raise errors.PdfUnavailable(f"Поддержка PDF недоступна: {exc}") from exc
        except pdf_parser.PdfTextLimit as exc:
            raise errors.PdfTooLarge(f"Файл {filename}: {exc}") from exc
        except pdf_parser.PdfPagesLimit as exc:
            raise errors.InvalidPdf(f"Файл {filename}: {exc}") from exc
        except pdf_parser.OcrFailed as exc:
            raise errors.OcrFailed(f"Файл {filename}: {exc}") from exc
        except pdf_parser.InvalidPdf as exc:
            raise errors.InvalidPdf(f"Файл {filename}: {exc}") from exc
        except pdf_parser.PdfError as exc:
            raise errors.InvalidPdf(f"Файл {filename}: {exc}") from exc

        warnings: list[str] = []
        if extracted.ocr_pages:
            warnings.append(
                f"Текст распознан OCR на {extracted.ocr_pages} из "
                f"{extracted.pages} страниц."
            )
        if not extracted.text.strip():
            warnings.append("После распознавания PDF текст оказался пустым.")
        try:
            features = features_from_text(extracted.text)
        except CoreFeatureExtractionUnavailable as exc:
            raise errors.FeatureExtractionUnavailable(
                f"Извлечение признаков недоступно: {exc}"
            ) from exc
        except FeatureError as exc:
            raise errors.FeatureExtractionError(
                f"Не удалось извлечь признаки: {exc}"
            ) from exc

        prediction = self._predict(
            bundle,
            features,
            include_explanation=include_explanation,
            top_k=top_k,
        )
        return PdfDocumentResult(
            filename=filename,
            pages=extracted.pages,
            text_pages=extracted.text_pages,
            ocr_pages=extracted.ocr_pages,
            text_chars=len(extracted.text),
            result=self._to_response(bundle, prediction, warnings),
        )

    def _resolve_top_k(self, top_k: int | None) -> int:
        """Берёт top_k из запроса или значение по умолчанию из настроек."""
        resolved = self._settings.top_k if top_k is None else top_k
        if not 1 <= resolved <= 20:
            raise errors.InvalidRequest("top_k должен лежать в диапазоне 1..20.")
        return resolved

    def _require_bundle(self) -> ModelBundle:
        """Возвращает модель или поднимает ошибку недоступности."""
        if self._bundle is None:
            detail = self._load_error or "Модель не загружена."
            raise errors.ModelUnavailable(f"Модель недоступна: {detail}")
        return self._bundle

    def _resolve_features(self, request: CheckRequest) -> tuple[dict[str, float], list[str]]:
        """Преобразует входные данные запроса в проверенный вектор признаков."""
        if request.features is not None:
            try:
                return validate_features(request.features), []
            except FeatureError as exc:
                raise errors.InvalidFeatures(f"Некорректные признаки: {exc}") from exc
        if request.email_text is None:
            raise errors.InvalidRequest(
                "Нужно передать ровно одно поле: features или email_text."
            )
        raw = request.email_text
        if len(raw) > self._settings.max_email_chars:
            raise errors.EmailTooLarge(
                f"Размер письма {len(raw)} символов превышает лимит "
                f"{self._settings.max_email_chars}."
            )
        try:
            parsed = parse_email_text(raw)
        except ParserEmailTooLarge as exc:
            raise errors.EmailTooLarge(str(exc)) from exc
        warnings: list[str] = []
        if any(marker in raw.lower() for marker in _HTML_MARKERS):
            warnings.append(
                "Письмо содержало HTML-разметку; для анализа использован очищенный текст."
            )
        if not parsed.strip():
            warnings.append("После разбора письма текст оказался пустым.")
        try:
            features = features_from_text(parsed)
        except CoreFeatureExtractionUnavailable as exc:
            raise errors.FeatureExtractionUnavailable(
                f"Извлечение признаков недоступно: {exc}"
            ) from exc
        except FeatureError as exc:
            raise errors.FeatureExtractionError(
                f"Не удалось извлечь признаки: {exc}"
            ) from exc
        return features, warnings

    def _predict(
        self,
        bundle: ModelBundle,
        features: Mapping[str, float],
        *,
        include_explanation: bool,
        top_k: int,
    ) -> Prediction:
        """Вызывает модель с заданными параметрами объяснения."""
        try:
            return bundle.check(
                features,
                explain=include_explanation,
                top_k=top_k,
            )
        except FeatureContractError as exc:
            raise errors.ModelUnavailable(
                f"Модель несовместима с контрактом признаков: {exc}"
            ) from exc

    def _to_response(
        self,
        bundle: ModelBundle,
        prediction: Prediction,
        warnings: Sequence[str],
    ) -> CheckResponse:
        """Переводит прогноз модели в контракт HTTP-ответа."""
        score = float(prediction.probability)
        confidence = score if prediction.is_phishing else 1.0 - score
        model_version = str(bundle.metadata.get("model_version", "unknown"))
        return CheckResponse(
            verdict=prediction.verdict,
            is_phishing=prediction.is_phishing,
            score=score,
            threshold=float(prediction.threshold),
            confidence=confidence,
            model_version=model_version,
            explanations=[
                FeatureContributionOut(
                    name=item.name,
                    value=float(item.value),
                    baseline=float(item.baseline),
                    contribution=float(item.contribution),
                    direction=item.direction,
                )
                for item in prediction.contributions
            ],
            warnings=list(warnings),
        )

    def _increment_errors(self) -> None:
        """Увеличивает счётчик доменных ошибок."""
        with self._lock:
            self._counters.errors_total += 1

    @staticmethod
    def _indexed_error(exc: errors.DomainError, index: int) -> errors.DomainError:
        """Возвращает ошибку того же типа с указанием индекса элемента пакета."""
        return type(exc)(f"Элемент items[{index}]: {exc.message}")

    @staticmethod
    def _metadata_str(metadata: Mapping[str, object], key: str) -> str | None:
        """Извлекает строковое значение метаданных модели."""
        value = metadata.get(key)
        return value if isinstance(value, str) else None

    @staticmethod
    def _metadata_int(metadata: Mapping[str, object], key: str) -> int | None:
        """Извлекает целочисленное значение метаданных модели."""
        value = metadata.get(key)
        return int(value) if isinstance(value, int) else None
