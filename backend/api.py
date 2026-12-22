"""HTTP-слой PhishNet: создание приложения и маршруты."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from backend import errors
from backend.config import Settings
from backend.schemas import (
    BatchRequest,
    BatchResponse,
    CheckRequest,
    CheckResponse,
    CsvBatchResponse,
    FileBatchResponse,
    HealthResponse,
    PdfBatchResponse,
    StatusResponse,
)
from backend.service import DetectorService

API_TITLE = "PhishNet"
API_VERSION = "1.0.0"

_VALIDATION_MESSAGES: dict[str, str] = {
    "missing": "Обязательное поле отсутствует.",
    "extra_forbidden": "Передано неизвестное поле.",
    "float_parsing": "Ожидается число.",
    "float_type": "Ожидается число.",
    "int_parsing": "Ожидается целое число.",
    "int_type": "Ожидается целое число.",
    "bool_parsing": "Ожидается логическое значение.",
    "bool_type": "Ожидается логическое значение.",
    "string_type": "Ожидается строка.",
    "dict_type": "Ожидается объект со значениями признаков.",
    "model_type": "Ожидается объект.",
    "model_attributes_type": "Ожидается объект.",
    "list_type": "Ожидается массив.",
    "tuple_type": "Ожидается массив.",
    "json_invalid": "Тело запроса не является корректным JSON.",
    "json_type": "Ожидается корректный JSON.",
    "too_short": "Передано слишком мало элементов.",
    "too_long": "Передано слишком много элементов.",
    "string_too_short": "Строка слишком короткая.",
    "string_too_long": "Строка слишком длинная.",
    "greater_than_equal": "Значение меньше допустимого минимума.",
    "less_than_equal": "Значение больше допустимого максимума.",
    "greater_than": "Значение должно быть больше допустимого минимума.",
    "less_than": "Значение должно быть меньше допустимого максимума.",
    "literal_error": "Недопустимое значение.",
    "enum": "Недопустимое значение.",
    "finite_number": "Значение должно быть конечным числом.",
}


def _validation_message(error: Mapping[str, Any]) -> str:
    """Возвращает сообщение валидатора на русском языке."""
    error_type = str(error.get("type", ""))
    context = error.get("ctx")
    if error_type == "value_error" and isinstance(context, Mapping):
        inner = context.get("error")
        if isinstance(inner, Exception) and str(inner):
            return str(inner)
        if isinstance(inner, str) and inner:
            return inner
    return _VALIDATION_MESSAGES.get(error_type, "Некорректное значение.")


def _get_service(request: Request) -> DetectorService:
    """Достаёт сервис из состояния приложения."""
    service = getattr(request.app.state, "service", None)
    if not isinstance(service, DetectorService):
        raise errors.ModelUnavailable("Сервис ещё не инициализирован.")
    return service


def _mark_binary_uploads(schema: dict[str, Any]) -> None:
    """Возвращает файловым полям ``format: binary`` вместо ``contentMediaType``.

    FastAPI 0.129+ описывает ``UploadFile`` через ``contentMediaType``, но
    Swagger UI 5.x не распознаёт по нему загрузку файла: рисует массив строк с
    кнопкой «Add string item» и подставляет двоичный пример. Замена на
    ``format: binary`` возвращает обычный выбор файлов.
    """
    definitions = schema.get("components", {}).get("schemas", {})
    if not isinstance(definitions, dict):
        return
    binary_types = {"application/octet-stream", "application/pdf"}

    def mark(target: dict[str, Any]) -> None:
        if target.get("contentMediaType") in binary_types:
            target.pop("contentMediaType", None)
            target["format"] = "binary"

    for definition in definitions.values():
        if not isinstance(definition, dict):
            continue
        properties = definition.get("properties", {})
        if not isinstance(properties, dict):
            continue
        for prop in properties.values():
            if not isinstance(prop, dict):
                continue
            mark(prop)
            items = prop.get("items")
            if isinstance(items, dict):
                mark(items)


def create_app(
    settings: Settings | None = None,
    service: DetectorService | None = None,
) -> FastAPI:
    """Создаёт приложение FastAPI с заданными настройками или готовым сервисом."""
    resolved_settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Загружает модель при старте приложения."""
        app.state.service = (
            service
            if service is not None
            else DetectorService.from_settings(resolved_settings)
        )
        yield

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        description=(
            "Сервис обнаружения фишинговых писем. Принимает готовые признаки письма "
            "или сырой текст, возвращает вердикт, вероятность фишинга и объяснение "
            "вклада признаков."
        ),
        lifespan=lifespan,
    )
    if service is not None:
        app.state.service = service

    original_openapi = app.openapi

    def openapi_with_binary_uploads() -> dict[str, Any]:
        """Отдаёт схему OpenAPI с корректной разметкой загрузки файлов."""
        schema = original_openapi()
        _mark_binary_uploads(schema)
        return schema

    app.openapi = openapi_with_binary_uploads  # type: ignore[method-assign]

    @app.middleware("http")
    async def count_requests(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Учитывает каждый HTTP-запрос в счётчиках сервиса."""
        active = getattr(request.app.state, "service", None)
        if isinstance(active, DetectorService):
            active.record_request()
        return await call_next(request)

    @app.exception_handler(errors.DomainError)
    async def handle_domain_error(
        request: Request,
        exc: errors.DomainError,
    ) -> JSONResponse:
        """Отдаёт доменную ошибку с нужным статусом без трассировки."""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Отдаёт ошибки валидации с русскими сообщениями и путями полей."""
        details = [
            {
                "loc": list(error.get("loc", ())),
                "msg": _validation_message(error),
                "type": str(error.get("type", "value_error")),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "detail": details,
                "code": "validation_error",
                "message": "Запрос не прошёл валидацию.",
            },
        )

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["operations"],
        summary="Проверка жизнеспособности",
        description="Всегда отвечает 200, если процесс жив; готовность видна в поле ready.",
    )
    def health(request: Request) -> HealthResponse:
        """Возвращает состояние жизнеспособности сервиса."""
        active = getattr(request.app.state, "service", None)
        if isinstance(active, DetectorService):
            return active.health()
        return HealthResponse(status="degraded", ready=False, model_loaded=False)

    @app.get(
        "/status",
        response_model=StatusResponse,
        tags=["operations"],
        summary="Статус сервиса и модели",
        description="Отдаёт готовность, метаданные модели, счётчики и причину деградации.",
        responses={503: {"description": "Сервис не инициализирован."}},
    )
    def status(service: DetectorService = Depends(_get_service)) -> StatusResponse:
        """Возвращает диагностический статус сервиса."""
        return service.status()

    @app.post(
        "/check",
        response_model=CheckResponse,
        tags=["predictions"],
        summary="Проверить одно письмо",
        description=(
            "Принимает ровно один источник данных: готовые признаки features "
            "или сырой текст email_text."
        ),
        responses={
            413: {"description": "Текст письма превышает лимит."},
            422: {"description": "Некорректные входные данные."},
            503: {"description": "Модель или извлечение признаков недоступны."},
        },
    )
    def check(
        payload: CheckRequest,
        service: DetectorService = Depends(_get_service),
    ) -> CheckResponse:
        """Проверяет одно письмо."""
        return service.check(payload)

    @app.post(
        "/batch",
        response_model=BatchResponse,
        tags=["predictions"],
        summary="Проверить пакет писем",
        description=(
            "Проверяет список писем, прерываясь на первой ошибке и указывая "
            "индекс проблемного элемента."
        ),
        responses={
            413: {"description": "Текст одного из писем превышает лимит."},
            422: {"description": "Некорректные данные или превышен размер пакета."},
            503: {"description": "Модель или извлечение признаков недоступны."},
        },
    )
    def batch(
        payload: BatchRequest,
        service: DetectorService = Depends(_get_service),
    ) -> BatchResponse:
        """Проверяет пакет писем."""
        return service.check_many(payload.items)

    @app.post(
        "/check/pdf",
        response_model=PdfBatchResponse,
        tags=["predictions"],
        summary="Проверить один или несколько PDF-файлов",
        description=(
            "Принимает PDF как multipart/form-data (поле files, можно несколько "
            "файлов). Текст берётся из текстового слоя, а сканированные страницы "
            "распознаются OCR, после чего классифицируются моделью."
        ),
        responses={
            413: {"description": "PDF или распознанный текст превышает лимит."},
            422: {"description": "Файл не является PDF или превышен лимит страниц."},
            503: {"description": "Модель, поддержка PDF или OCR недоступны."},
        },
    )
    def check_pdf(
        files: list[UploadFile] = File(
            ...,
            description="PDF-файлы для проверки; допускается несколько.",
        ),
        include_explanation: bool = Form(
            True,
            description="Возвращать вклад признаков в прогноз.",
        ),
        top_k: int | None = Form(
            None,
            ge=1,
            le=20,
            description="Сколько объяснений вернуть; по умолчанию из настроек.",
        ),
        force_ocr: bool = Form(
            False,
            description="Распознавать OCR все страницы, даже если есть текстовый слой.",
        ),
        service: DetectorService = Depends(_get_service),
    ) -> PdfBatchResponse:
        """Проверяет загруженные PDF-файлы через OCR и модель."""
        if len(files) > service.settings.max_pdf_files:
            raise errors.TooManyPdfFiles(
                f"Передано {len(files)} PDF-файлов, "
                f"допустимо не больше {service.settings.max_pdf_files}."
            )
        limit = service.settings.max_pdf_bytes
        documents: list[tuple[str, bytes]] = []
        for upload in files:
            data = upload.file.read(limit + 1)
            filename = (upload.filename or "document.pdf")[:200]
            documents.append((filename, data))
        return service.check_pdfs(
            documents,
            include_explanation=include_explanation,
            top_k=top_k,
            force_ocr=force_ocr,
        )

    @app.post(
        "/check/files",
        response_model=FileBatchResponse,
        tags=["predictions"],
        summary="Проверить один или несколько файлов",
        description=(
            "Принимает PDF, DOCX, PNG или JPEG как multipart/form-data (поле "
            "files, можно несколько файлов). Извлекает текст, страницы, QR-коды "
            "и классифицирует содержимое моделью."
        ),
        responses={
            413: {"description": "Файл или извлечённый текст превышает лимит."},
            422: {
                "description": (
                    "Формат не поддерживается, файл повреждён или превышено "
                    "количество файлов."
                )
            },
            503: {"description": "Модель, извлечение файлов или OCR недоступны."},
        },
    )
    def check_files(
        files: list[UploadFile] = File(
            ...,
            description="Файлы для проверки; допускается несколько.",
        ),
        include_explanation: bool = Form(
            True,
            description="Возвращать вклад признаков в прогноз.",
        ),
        top_k: int | None = Form(
            None,
            ge=1,
            le=20,
            description="Сколько объяснений вернуть; по умолчанию из настроек.",
        ),
        service: DetectorService = Depends(_get_service),
    ) -> FileBatchResponse:
        """Проверяет загруженные файлы через извлечение текста и модель."""
        if len(files) > service.settings.max_files:
            raise errors.TooManyFiles(
                f"Передано {len(files)} файлов, "
                f"допустимо не больше {service.settings.max_files}."
            )
        limit = service.settings.max_file_bytes
        documents: list[tuple[str, bytes]] = []
        for upload in files:
            data = upload.file.read(limit + 1)
            filename = (upload.filename or "document")[:200]
            documents.append((filename, data))
        return service.check_files(
            documents,
            include_explanation=include_explanation,
            top_k=top_k,
        )

    @app.post(
        "/check/csv",
        response_model=CsvBatchResponse,
        tags=["predictions"],
        summary="Проверить CSV-файл",
        description=(
            "Принимает CSV как multipart/form-data (поле file). В режиме text "
            "классифицирует текст строк, в режиме features — готовые векторы "
            "признаков."
        ),
        responses={
            413: {"description": "CSV-файл или текст строки превышает лимит."},
            422: {
                "description": (
                    "Файл не является корректным CSV, пуст или превышен лимит строк."
                )
            },
            503: {"description": "Модель или извлечение признаков недоступны."},
        },
    )
    def check_csv(
        file: UploadFile = File(
            ...,
            description="CSV-файл для проверки.",
        ),
        mode: Literal["text", "features"] = Form(
            "text",
            description="Режим разбора: текст писем или готовые признаки.",
        ),
        text_column: str | None = Form(
            None,
            description="Имя колонки с текстом письма в режиме text.",
        ),
        include_explanation: bool = Form(
            True,
            description="Возвращать вклад признаков в прогноз.",
        ),
        top_k: int | None = Form(
            None,
            ge=1,
            le=20,
            description="Сколько объяснений вернуть; по умолчанию из настроек.",
        ),
        service: DetectorService = Depends(_get_service),
    ) -> CsvBatchResponse:
        """Проверяет загруженный CSV-файл."""
        limit = service.settings.max_file_bytes
        data = file.file.read(limit + 1)
        filename = (file.filename or "dataset.csv")[:200]
        return service.check_csv(
            filename,
            data,
            mode=mode,
            text_column=text_column,
            include_explanation=include_explanation,
            top_k=top_k,
        )

    return app


app = create_app()
