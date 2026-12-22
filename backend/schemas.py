"""Pydantic-схемы запросов и ответов HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CheckRequest(BaseModel):
    """Запрос проверки одного письма.

    Ровно одно из полей ``features`` или ``email_text`` должно быть заполнено.
    """

    features: dict[str, float] | None = Field(
        default=None,
        description=(
            "Готовые признаки письма: ровно 35 числовых значений, "
            "имена и порядок заданы контрактом модели."
        ),
    )
    email_text: str | None = Field(
        default=None,
        description="Сырой текст письма, включая заголовки MIME при их наличии.",
    )
    include_explanation: bool = Field(
        default=True,
        description="Возвращать вклад признаков в прогноз (окклюзионное объяснение).",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Сколько наиболее значимых признаков вернуть в explanations.",
    )

    @model_validator(mode="after")
    def _validate_single_source(self) -> "CheckRequest":
        """Проверяет, что источником данных является ровно одно поле."""
        provided = int(self.features is not None) + int(self.email_text is not None)
        if provided != 1:
            raise ValueError(
                "Нужно передать ровно одно поле: features или email_text."
            )
        return self


class BatchRequest(BaseModel):
    """Пакет запросов проверки."""

    items: list[CheckRequest] = Field(
        ...,
        min_length=1,
        description=(
            "Список запросов проверки. Максимальный размер задаётся настройкой "
            "PHISHNET_MAX_BATCH_SIZE."
        ),
    )


class FeatureContributionOut(BaseModel):
    """Вклад одного признака в прогноз по сравнению с тренировочной медианой."""

    name: str = Field(description="Имя признака из контракта модели.")
    value: float = Field(description="Значение признака в проверяемом письме.")
    baseline: float = Field(description="Тренировочная медиана признака (базовое значение).")
    contribution: float = Field(
        description=(
            "Изменение вероятности фишинга относительно базового значения; "
            "положительное значение повышает риск."
        )
    )
    direction: Literal["increases_phishing_risk", "decreases_phishing_risk"] = Field(
        description="Направление влияния признака на риск фишинга."
    )


class CheckResponse(BaseModel):
    """Результат проверки одного письма."""

    verdict: Literal["phishing", "safe"] = Field(description="Итоговый вердикт.")
    is_phishing: bool = Field(description="Флаг фишингового письма.")
    score: float = Field(description="Вероятность фишинга в диапазоне 0..1.")
    threshold: float = Field(description="Порог классификации, применённый моделью.")
    confidence: float = Field(
        description="Уверенность в выбранном вердикте: score для фишинга, иначе 1 - score."
    )
    model_version: str = Field(description="Версия загруженной модели.")
    explanations: list[FeatureContributionOut] = Field(
        default_factory=list,
        description="Наиболее значимые признаки; пусто, если объяснение не запрошено.",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Предупреждения о нештатной обработке письма.",
    )


class BatchResponse(BaseModel):
    """Результат пакетной проверки писем."""

    results: list[CheckResponse] = Field(description="Результаты в порядке входных элементов.")
    total: int = Field(description="Количество проверенных писем.")
    phishing_count: int = Field(description="Количество писем с вердиктом phishing.")
    safe_count: int = Field(description="Количество писем с вердиктом safe.")
    elapsed_ms: float = Field(description="Время обработки пакета в миллисекундах.")


class PdfDocumentResult(BaseModel):
    """Результат проверки одного PDF-документа."""

    filename: str = Field(description="Имя загруженного файла.")
    pages: int = Field(description="Количество страниц в PDF.")
    text_pages: int = Field(description="Страницы, текст которых взят из текстового слоя.")
    ocr_pages: int = Field(description="Страницы, распознанные через OCR.")
    text_chars: int = Field(description="Длина распознанного текста в символах.")
    result: CheckResponse = Field(description="Результат классификации распознанного текста.")


class PdfBatchResponse(BaseModel):
    """Результат проверки одного или нескольких PDF-файлов."""

    results: list[PdfDocumentResult] = Field(
        description="Результаты в порядке загруженных файлов."
    )
    total: int = Field(description="Количество проверенных документов.")
    phishing_count: int = Field(description="Количество документов с вердиктом phishing.")
    safe_count: int = Field(description="Количество документов с вердиктом safe.")
    elapsed_ms: float = Field(description="Время обработки запроса в миллисекундах.")


class FileDocumentResult(BaseModel):
    """Результат проверки одного документа произвольного формата."""

    filename: str = Field(description="Имя загруженного файла.")
    format: str = Field(description="Определённый формат файла.")
    text_chars: int = Field(description="Длина извлечённого текста в символах.")
    pages: int | None = Field(
        default=None,
        description="Количество страниц документа, если применимо.",
    )
    text_pages: int | None = Field(
        default=None,
        description="Количество страниц, текст которых взят из текстового слоя.",
    )
    ocr_pages: int | None = Field(
        default=None,
        description="Количество страниц, распознанных через OCR.",
    )
    qr_payloads: list[str] = Field(
        default_factory=list,
        description="Содержимое найденных QR-кодов.",
    )
    result: CheckResponse = Field(description="Результат классификации извлечённого текста.")


class FileBatchResponse(BaseModel):
    """Результат проверки одного или нескольких файлов."""

    results: list[FileDocumentResult] = Field(
        description="Результаты в порядке загруженных файлов."
    )
    total: int = Field(description="Количество проверенных файлов.")
    phishing_count: int = Field(description="Количество файлов с вердиктом phishing.")
    safe_count: int = Field(description="Количество файлов с вердиктом safe.")
    elapsed_ms: float = Field(description="Время обработки запроса в миллисекундах.")


class CsvBatchResponse(BatchResponse):
    """Результат проверки строк CSV-файла."""

    warnings: list[str] = Field(
        default_factory=list,
        description="Предупреждения разбора CSV-файла.",
    )
    mode: Literal["text", "features"] = Field(
        description="Режим разбора CSV: текст писем или готовые признаки.",
    )
    text_column: str | None = Field(
        default=None,
        description="Имя колонки с текстом письма в режиме text.",
    )


class HealthResponse(BaseModel):
    """Ответ проверки жизнеспособности сервиса."""

    status: Literal["ok", "degraded"] = Field(description="Состояние сервиса.")
    ready: bool = Field(description="Готов ли сервис принимать запросы.")
    model_loaded: bool = Field(description="Загружена ли модель.")


class ServiceLimits(BaseModel):
    """Действующие ограничения сервиса."""

    max_email_chars: int = Field(description="Максимальный размер текста письма в символах.")
    max_batch_size: int = Field(description="Максимальное количество элементов в пакете.")
    default_top_k: int = Field(description="Количество объяснений по умолчанию.")
    max_pdf_bytes: int = Field(description="Максимальный размер одного PDF-файла в байтах.")
    max_pdf_files: int = Field(description="Максимальное количество PDF-файлов в запросе.")
    max_pdf_pages: int = Field(description="Максимальное количество страниц в одном PDF.")
    max_file_bytes: int = Field(description="Максимальный размер одного загружаемого файла в байтах.")
    max_files: int = Field(description="Максимальное количество файлов в одном запросе.")
    max_image_pixels: int = Field(description="Максимальное количество пикселей изображения.")
    max_docx_uncompressed_bytes: int = Field(
        description="Максимальный распакованный размер DOCX-файла в байтах."
    )
    max_csv_rows: int = Field(description="Максимальное количество строк данных в CSV.")
    max_qr_payload_chars: int = Field(description="Максимальная длина содержимого QR-кода в символах.")


class RequestCounters(BaseModel):
    """Счётчики обработанных запросов."""

    requests_total: int = Field(description="Всего HTTP-запросов к сервису.")
    checks_total: int = Field(description="Всего одиночных проверок /check.")
    batch_requests_total: int = Field(description="Всего пакетных проверок /batch.")
    pdf_requests_total: int = Field(description="Всего проверок PDF /check/pdf.")
    pdf_documents_total: int = Field(description="Всего распознанных PDF-документов.")
    file_requests_total: int = Field(description="Всего проверок файлов /check/files.")
    file_documents_total: int = Field(description="Всего успешно проверенных файлов.")
    csv_requests_total: int = Field(description="Всего проверок CSV /check/csv.")
    items_scored_total: int = Field(description="Всего успешно оценённых писем в пакетах.")
    errors_total: int = Field(description="Всего доменных ошибок, возвращённых клиентам.")


class StatusResponse(BaseModel):
    """Диагностический статус сервиса и сводка метаданных модели."""

    status: Literal["ok", "degraded"] = Field(description="Состояние сервиса.")
    ready: bool = Field(description="Готов ли сервис обрабатывать запросы.")
    model_loaded: bool = Field(description="Загружена ли модель.")
    model_path: str = Field(description="Путь к файлу модели, настроенный на сервере.")
    model_name: str | None = Field(default=None, description="Имя выбранной модели.")
    model_version: str | None = Field(default=None, description="Версия модели.")
    threshold: float | None = Field(default=None, description="Порог классификации модели.")
    feature_count: int | None = Field(default=None, description="Количество признаков модели.")
    trained_at: str | None = Field(default=None, description="Время обучения в формате ISO-8601 UTC.")
    dataset_sha256: str | None = Field(default=None, description="SHA-256 обучающего набора данных.")
    dataset_rows: int | None = Field(default=None, description="Количество строк обучающего набора.")
    label_distribution: dict[str, int] | None = Field(
        default=None,
        description="Распределение классов в обучающем наборе.",
    )
    sklearn_version: str | None = Field(default=None, description="Версия scikit-learn модели.")
    python_version: str | None = Field(default=None, description="Версия Python, использованная при обучении.")
    uptime_seconds: float = Field(description="Время работы процесса в секундах.")
    started_at: str = Field(description="Время запуска сервиса в формате ISO-8601 UTC.")
    limits: ServiceLimits = Field(description="Действующие ограничения сервиса.")
    counters: RequestCounters = Field(description="Счётчики запросов.")
    load_error: str | None = Field(
        default=None,
        description="Причина недоступности модели; null, если модель загружена.",
    )
