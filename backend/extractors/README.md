# ТЗ: извлекатели файлов

Техническое задание на модули извлечения текста и данных из файлов новых
форматов (`docx.py`, `image.py`, `qr.py`, `csv.py`) для backend-сервиса
PhishNet. Базовая часть пакета (`base.py`, `dispatch.py`, `pdf.py`) уже
реализована и является контрактом: отступать от имён, сигнатур, полей
датаклассов и текстов ошибок нельзя.

## 1. Состав пакета

```text
backend/extractors/
├── __init__.py   # готово: реэкспорт base + dispatch, без тяжёлых импортов
├── base.py       # готово: CsvMode, ExtractLimits, ExtractedDocument, CsvRecord, ParsedCsv, исключения
├── dispatch.py   # готово: detect_format, extract_document, parse_csv (ленивые импорты)
├── pdf.py        # готово: адаптер над backend/pdf_parser.py
├── docx.py       # реализовать: извлечение текста DOCX
├── image.py      # реализовать: OCR и QR для PNG/JPEG
├── qr.py         # реализовать: декодирование QR-кодов
├── csv.py        # реализовать: parse_csv для режимов text/features
└── README.md     # это ТЗ
```

`backend/pdf_parser.py` трогать **нельзя**. `backend/requirements.txt` и
`Dockerfile` — только в объёме, необходимом для QR-зависимости (см. § 6.3),
если это согласовано с владельцем задачи.

## 2. Контракт `base.py` (уже реализован)

Точные поля и значения по умолчанию:

```python
CsvMode = Literal["text", "features"]

@dataclass(frozen=True)
class ExtractLimits:
    max_bytes: int
    max_chars: int
    max_image_pixels: int
    max_docx_uncompressed_bytes: int
    max_csv_rows: int
    max_qr_payload_chars: int
    max_pdf_pages: int
    pdf_ocr_dpi: int
    ocr_language: str
    ocr_timeout: float
    tesseract_cmd: str | None = None

@dataclass(frozen=True)
class ExtractedDocument:
    text: str
    format: str
    warnings: tuple[str, ...] = ()
    pages: int | None = None
    text_pages: int | None = None
    ocr_pages: int | None = None
    qr_payloads: tuple[str, ...] = ()

@dataclass(frozen=True)
class CsvRecord:
    row_number: int                  # 1-based номер строки данных, без заголовка
    email_text: str | None = None
    features: dict[str, float] | None = None

@dataclass(frozen=True)
class ParsedCsv:
    records: tuple[CsvRecord, ...]
    mode: CsvMode
    text_column: str | None = None
    warnings: tuple[str, ...] = ()
```

Иерархия исключений (все сообщения — на русском):

```text
ExtractError(ValueError)
├── UnsupportedFormat
├── InvalidFile
├── FileTooLarge
├── ExtractionLimitExceeded
├── ExtractionFailed
└── ExtractorUnavailable
```

Правила выбора исключений:

| Исключение | Когда выбрасывать |
| --- | --- |
| `UnsupportedFormat` | Формат/режим не поддерживается извлекателем (в основном для dispatch). |
| `InvalidFile` | Файл повреждён, не является заявленным форматом, отсутствует обязательная часть, нарушен контракт CSV-заголовка/значений, превышен лимит страниц PDF. |
| `FileTooLarge` | Размер исходных данных (`max_bytes`) или извлечённого текста (`max_chars`) превышает лимит. |
| `ExtractionLimitExceeded` | Защитные лимиты: распакованный DOCX (`max_docx_uncompressed_bytes`), пиксели изображения (`max_image_pixels`), строки CSV (`max_csv_rows`), длина QR-payload (`max_qr_payload_chars`). |
| `ExtractionFailed` | Внутренняя ошибка обработки, не сводящаяся к повреждённому файлу (например, сбой OCR в `pdf_parser`). |
| `ExtractorUnavailable` | Не установлен модуль/зависимость (Pillow, QR-декодер, pytesseract, pdfium) или модуль извлекателя нельзя импортировать. |

## 3. Контракт извлекателей (реализовать)

### 3.1. Документы

`backend/extractors/docx.py`, `backend/extractors/image.py`:

```python
def extract(data: bytes, *, limits: ExtractLimits) -> ExtractedDocument: ...
```

- Возвращают именно `ExtractedDocument` (не dict, не подкласс вне пакета).
- Не должны быть генераторами/корутинами — обычные синхронные функции.
- Принимают `bytes` (при необходимости допускается `bytearray`/`memoryview`,
  но контрактный тип — `bytes`).

### 3.2. CSV

`backend/extractors/csv.py`:

```python
def parse_csv(
    data: bytes,
    *,
    limits: ExtractLimits,
    mode: CsvMode,
    text_column: str | None = None,
) -> ParsedCsv: ...
```

- Возвращает именно `ParsedCsv`.
- Вызывается из `backend.extractors.dispatch.parse_csv`, который передаёт
  аргументы по именам: `parser(data, limits=limits, mode=mode, text_column=text_column)`.

## 4. `dispatch.py` (уже реализован, поведение менять нельзя)

### 4.1. `detect_format`

```python
def detect_format(
    data: bytes | bytearray | memoryview,
    filename: str | None = None,
) -> str | None: ...
```

Порядок проверок строго такой:

1. Тип `data` не `bytes`/`bytearray`/`memoryview` → `TypeError`.
2. Первые 1024 байта после `lstrip()` начинаются с `%PDF-` → `"pdf"`.
3. Сигнатура PNG `\x89PNG\r\n\x1a\n` → `"png"`.
4. Сигнатура JPEG `\xff\xd8\xff` → `"jpg"`.
5. Сигнатура ZIP `PK\x03\x04`, внутри архив открывается `zipfile.ZipFile`,
   и в `namelist()` есть ровно `"word/document.xml"` → `"docx"`.
   Обычный ZIP без него, битый ZIP (`zipfile.BadZipFile`, `OSError`) → не
   `"docx"`, проверки продолжаются.
6. Имя файла (если передано) оканчивается на `.csv` без учёта регистра → `"csv"`.
7. Иначе `None`.

### 4.2. `extract_document`

```python
def extract_document(
    data: bytes,
    format_name: str,
    *,
    limits: ExtractLimits,
) -> ExtractedDocument: ...
```

Маршрутизация: `pdf → backend.extractors.pdf:extract`,
`docx → backend.extractors.docx:extract`,
`png` и `jpg → backend.extractors.image:extract`.
`csv` через `extract_document` не поддерживается (для него — `parse_csv`).
Неизвестный формат → `UnsupportedFormat`.
Модуль импортируется лениво через `importlib.import_module` только при вызове.
Ошибка импорта (`ImportError`, включая `ModuleNotFoundError`), отсутствующий
или невызываемый атрибут `extract` → `ExtractorUnavailable`.
Если функция вернула не `ExtractedDocument` → `ExtractionFailed`.

### 4.3. `parse_csv` (dispatch)

Лениво импортирует `backend.extractors.csv` и вызывает `parse_csv`.
Ошибка импорта/нет атрибута → `ExtractorUnavailable`.
Результат не `ParsedCsv` → `ExtractionFailed`.
Исключения извлекателей (`InvalidFile`, `FileTooLarge`,
`ExtractionLimitExceeded` и т.д.) пробрасываются без изменений.

## 5. `pdf.py` (уже реализован, эталон маппинга)

`backend/extractors/pdf.py` вызывает
`backend.pdf_parser.extract_text(data, max_pages=limits.max_pdf_pages,
max_chars=limits.max_chars, dpi=limits.pdf_ocr_dpi, force_ocr=False,
language=limits.ocr_language, timeout=limits.ocr_timeout,
tesseract_cmd=limits.tesseract_cmd)` и маппит ошибки:

| Ошибка `pdf_parser` | Исключение пакета |
| --- | --- |
| `OcrUnavailable`, `PdfSupportUnavailable` | `ExtractorUnavailable` |
| `PdfTextLimit` | `FileTooLarge` |
| `PdfPagesLimit` | `InvalidFile` |
| `OcrFailed` | `ExtractionFailed` |
| `InvalidPdf`, `PdfError` | `InvalidFile` |

Предупреждения:
- если `ocr_pages > 0` → `Текст распознан OCR на {ocr_pages} из {pages} страниц.`;
- если `text.strip()` пуст → `После распознавания PDF текст оказался пустым.`.

Возвращает `ExtractedDocument(text=..., format="pdf", warnings=...,
pages=..., text_pages=..., ocr_pages=...)`, `qr_payloads=()`.

## 6. Требования к реализуемым модулям

### 6.1. Общие запреты и правила

- **Никакой сети**: не импортировать и не использовать `requests`, `urllib`,
  `http.client`, `socket`, `httpx`, `aiohttp` и т.п.
- **Никакого FastAPI/Pydantic**: извлекатели не знают про HTTP, схемы и
  `DomainError`; они работают только с `bytes`, `ExtractLimits` и типами из
  `backend.extractors.base`.
- **Никакой записи на диск**: не использовать `tempfile`, `open(..., "w")`,
  `Path.write_*`, не сохранять промежуточные изображения/архивы. Вся работа —
  в памяти над переданными байтами.
- **Не менять глобальное состояние**: не трогать `os.environ`, не вызывать
  `chdir`, не менять настройки pytesseract глобально сверх того, что уже
  делает `backend.pdf_parser.ocr_image` (передавайте `tesseract_cmd` ему).
- **Ленивые импорты**: `import backend.extractors.image` / `.docx` / `.csv`
  не должен падать из-за отсутствия Pillow/QR-библиотек/OCR и не должен
  тянуть тяжёлые зависимости на уровне модуля. Импортируйте `PIL`, `zxingcpp`,
  `pyzbar`, `pytesseract`, `pypdfium2` внутри функций. `base.py` и `dispatch.py`
  уже используют только stdlib; `__init__.py` не должен импортировать
  `docx.py`, `image.py`, `qr.py`, `csv.py`, `pdf.py`.
- Все тексты исключений и предупреждений — на русском языке, без трассировок
  и без утечки внутренних путей.
- Не использовать `print` и логирование сырых данных письма.
- Код: `from __future__ import annotations`, type hints, 4 пробела, строки
  ~100 символов, русские docstrings, по возможности только stdlib (+
  разрешённые зависимости ниже).

### 6.2. `docx.py`

Назначение: извлечь читаемый текст из DOCX (Office Open XML), включая
таблицы, колонтитулы и гиперссылки.

Алгоритм:

1. Проверить `len(data) > limits.max_bytes` → `FileTooLarge` (если проверка
   `max_bytes` не выполнена вызывающим слоем).
2. Открыть `zipfile.ZipFile(io.BytesIO(data))`. `BadZipFile`, `OSError`,
   `ValueError` → `InvalidFile`. Это не ZIP или битый архив — `InvalidFile`.
3. **Защита от zip-bomb**: до чтения содержимого просуммировать
   `info.file_size` по всем `archive.infolist()`. Если сумма больше
   `limits.max_docx_uncompressed_bytes` → `ExtractionLimitExceeded`.
   Дополнительно проверять фактический размер прочитанных частей не больше
   лимита (защита от лживых заголовков ZIP). Не распаковывать архив целиком
   на диск.
4. Проверить наличие `word/document.xml`; его отсутствие → `InvalidFile`
   (в том числе зашифрованный DOCX или обычный ZIP).
5. Разобрать XML через `xml.etree.ElementTree` (защита от XXE: не
   использовать внешние сущности; для stdlib-парсера достаточно не
   передавать внешние резолверы, но не включать `resolve_entities`).
   Пространство имён WordprocessingML:
   `w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"`.
   Ошибка XML → `InvalidFile`.
6. **Основной текст** (`word/document.xml`): обходить элементы в порядке
   документа. Для каждого абзаца `w:p` собирать текст из `w:t` (включая
   вложенные `w:r`), `w:tab` → `\t`, `w:br`/`w:cr` → `\n`.
   Абзацы разделять `\n`.
7. **Таблицы**: обходить `w:tbl` в порядке документа; строки `w:tr`
   разделять `\n`, ячейки `w:tc` — символом `\t`; внутри ячейки абзацы
   склеивать `\n` (как в п. 6). Порядок текста в таблице должен
   соответствовать визуальному порядку строк/ячеек. Содержимое таблиц не
   дублировать при обходе.
8. **Гиперссылки**: разобрать `word/_rels/document.xml.rels` (если файла нет —
   просто нет гиперссылок, это не ошибка). Взять `Relationship` с `Id` и
   `Target`, у которых `Type` оканчивается на `/hyperlink`. Для каждого
   `w:hyperlink` в `word/document.xml` в порядке документа:
   видимый текст (из `w:t`) + при наличии цели ссылки добавить ` (URL)`.
   Если цели нет или `r:id` пуст — оставить только видимый текст. Если
   видимого текста нет, но URL есть — вывести сам URL. Так URL попадает в
   извлечённый текст (нужен для признаков фишинга).
9. **Колонтитулы**: после основного текста добавить содержимое частей
   `word/header*.xml` и `word/footer*.xml` (отсортировать по имени файла,
   собрать текст по правилам п. 6). Повторяющийся одинаковый текст
   колонтитулов не дублировать. Между блоками — `\n\n`.
10. Нормализовать переводы строк к `\n`, убрать лишние пустые строки
    (например, `\n{3,}` → `\n\n`), обрезать пробелы по краям.
11. Если `len(text) > limits.max_chars` → `FileTooLarge`.
12. Если итоговый `text.strip()` пуст — добавить предупреждение
    `Текст DOCX пуст.` (не ошибка).
13. Вернуть:
    ```python
    ExtractedDocument(
        text=text,
        format="docx",
        warnings=tuple(warnings),
        pages=None,
        text_pages=None,
        ocr_pages=None,
        qr_payloads=(),
    )
    ```

Рисунки/встроенные изображения DOCX не OCR-ить (OCR только у `image.py` и
PDF). Неподдерживаемые части (диаграммы и т.п.) пропускать без ошибки.
Поддерживаемый формат — `docx`; `doc` (старый бинарный Word) не
поддерживается и вернёт ошибку на уровне определения формата.

### 6.3. `image.py` и `qr.py`

Назначение: для PNG/JPEG распознать текст через OCR и извлечь QR-коды.

Зависимости:
- Pillow (`PIL`) — уже есть в `backend/requirements.txt`.
- QR-декодер: предпочтительно `zxing-cpp` (пакет импортируется как
  `zxingcpp`); допустим fallback `pyzbar`. Если используется `pyzbar`, в
  `Dockerfile` (на этапе установки системных пакетов) добавить `libzbar0`
  (`apt-get install -y libzbar0`), иначе `pyzbar` не импортируется.
  Зависимости добавлять в `backend/requirements.txt`; для `pyzbar` — вместе с
  `libzbar0` в `Dockerfile`. Если оба декодера недоступны, `qr.py` бросает
  `ExtractorUnavailable` с русским сообщением.
- OCR — **только** через существующий `backend.pdf_parser.ocr_image(image,
  language=limits.ocr_language, timeout=limits.ocr_timeout,
  tesseract_cmd=limits.tesseract_cmd)`. Не вызывать `pytesseract` напрямую и
  не рендерить страницы PDFium (PDFium/рендеринг PDF в этом модуле не нужен).

#### `image.py`

1. Проверить `len(data) > limits.max_bytes` → `FileTooLarge`.
2. Лениво импортировать Pillow; `ImportError` → `ExtractorUnavailable`.
   Открыть `Image.open(io.BytesIO(data))`.
   `UnidentifiedImageError`, `OSError`, `ValueError` → `InvalidFile`.
3. Проверить размер **до** полной декомпрессии:
   `width * height > limits.max_image_pixels` → `ExtractionLimitExceeded`.
   Учесть `Image.DecompressionBombError` (и предупреждение
   `DecompressionBombWarning` при необходимости) — тоже
   `ExtractionLimitExceeded`. После проверки выполнить `load()`; ошибки
   декодирования → `InvalidFile`. При необходимости привести к RGB
   (например, `convert("RGB")`), чтобы OCR и QR-декодер работали стабильно;
   RGBA/палитру/градации серого обрабатывать без падения.
4. Вызвать OCR через `backend.pdf_parser.ocr_image`. Маппинг ошибок:
   - `pdf_parser.OcrUnavailable` → `ExtractorUnavailable`;
   - `pdf_parser.OcrFailed` → `ExtractionFailed`;
   - `pdf_parser.PdfError`/прочие ошибки OCR → `ExtractionFailed`.
   Импорт `backend.pdf_parser` — ленивый (внутри функции).
5. Вызвать `qr.decode_qr_payloads(image, limits=limits)` (или
   `decode_qr_payloads(image, max_payload_chars=limits.max_qr_payload_chars)` —
   выберите один вариант и зафиксируйте в коде/тестах; рекомендуется
   передавать `max_payload_chars`). Получить кортеж строк.
6. **QR-коды** (`qr.py`):
   - Назначение: найти все QR-коды на изображении и вернуть уникальные
     payload-строки в порядке обнаружения.
   - Лениво попробовать `zxingcpp`; если не установлен — `pyzbar.pyzbar`
     (через `Image`). Если оба недоступны → `ExtractorUnavailable`
     («QR-декодер недоступен: установите zxing-cpp или pyzbar (+ libzbar0)»).
   - Для `pyzbar` оставлять только символы типа `QRCODE`. Для `zxingcpp`
     учитывать результаты с QR-форматом (если API возвращает формат;
     при сомнении — все QR).
   - Байты payload декодировать как UTF-8 с `errors="replace"` (или брать
     готовую строку `str` у `zxingcpp`). Пустые строки не добавлять.
   - Дедупликация: одинаковые payload оставлять один раз в первом
     появлении. Порядок — порядок обнаружения (для стабильности можно
     отсортировать результаты по координатам, если библиотека их отдаёт).
   - Для каждого уникального payload проверить
     `len(payload) > limits.max_qr_payload_chars` →
     `ExtractionLimitExceeded`.
   - **Отсутствие QR — не ошибка**: вернуть `()`.
7. Сформировать `text`: текст OCR (без изменения смысла, обрезать по краям),
   затем добавить каждый уникальный QR-payload (например, через `\n`, если
   payload ещё не содержится в тексте). Требование: payload есть и в
   `ExtractedDocument.qr_payloads`, и в `ExtractedDocument.text`.
   Проверить `len(text) > limits.max_chars` → `FileTooLarge`.
8. Вернуть:
   ```python
   ExtractedDocument(
       text=text,
       format="png" | "jpg",  # фактический формат исходника: "png" или "jpg"
       warnings=tuple(warnings),
       pages=1,
       text_pages=0,
       ocr_pages=1,
       qr_payloads=tuple(qr_payloads),
   )
   ```
   Предупреждение `После распознавания изображения текст оказался пустым.`,
   если итоговый `text.strip()` пуст. Если OCR вернул пустой текст, но QR
   найден — текст не пуст (содержит payload), ошибки нет.
9. Формат для `ExtractedDocument.format`: `"png"` для PNG и `"jpg"` для JPEG
   (можно определять по сигнатуре/`image.format`; для JPEG нормализовать
   `JPEG` → `"jpg"`, для PNG → `"png"`).

#### `qr.py`

Рекомендуемая сигнатура:

```python
def decode_qr_payloads(
    image: Any,
    *,
    max_payload_chars: int,
) -> tuple[str, ...]: ...
```

`image` — объект `PIL.Image.Image`, уже прошедший проверку пикселей в
`image.py`. Допустимо принимать `Any`, чтобы не импортировать Pillow на
уровне модуля. Если удобнее единая сигнатура с `limits: ExtractLimits`,
допускается `decode_qr_payloads(image, *, limits: ExtractLimits)`; главное,
чтобы лимит `max_qr_payload_chars` соблюдался, а `image.py` и тесты
использовали одну и ту же сигнатуру.

### 6.4. `csv.py`

Назначение: разобрать CSV в один из двух режимов.

1. Проверить `len(data) > limits.max_bytes` → `FileTooLarge`.
2. Проверить `mode`:
   - `"text"` — из каждой строки извлекается текст письма;
   - `"features"` — из каждой строки извлекаются 35 канонических признаков.
   Иное значение → `ExtractionFailed` (ошибка контракта вызова).
3. Декодирование байтов:
   - сначала `utf-8-sig` (снимает BOM);
   - при `UnicodeDecodeError` — `cp1251`;
   - если и это невозможно (или декодированный текст пуст/состоит из
     пробелов) → `InvalidFile`.
   Другие кодировки не поддерживаются. При декодировании через `cp1251`
   можно добавить предупреждение `CSV декодирован в кодировке cp1251.`.
   Проверить `len(decoded) > limits.max_chars` → `FileTooLarge`.
4. Определить разделитель: взять первые ~8 КБ текста, попробовать
   `csv.Sniffer().sniff(sample, delimiters=";,\\t|")`; при `csv.Error`
   использовать `,`. Учесть кавычки `"` (`quotechar='"'`) и переносы строк
   внутри кавычек через `csv.reader(io.StringIO(decoded, newline=""), ...)`.
5. Заголовок — первая непустая строка. Если строк нет или заголовок пуст →
   `InvalidFile`. Имена колонок обрезать по краям; дубликаты имён (после
   обрезки) → `InvalidFile`. Пустой файл/только заголовок:
   - файл без заголовка/данных → `InvalidFile`;
   - только заголовок без строк данных → `ParsedCsv(records=(), mode=mode,
     text_column=..., warnings=(...))` (допустимо; главное — не падать).
6. Строки данных нумеровать с 1 после заголовка (`row_number`). Полностью
   пустые строки (все ячейки пустые/пробельные) пропускать, сохраняя
   физическую нумерацию: первая строка после заголовка имеет `row_number=1`,
   следующая — 2 и т.д. (после пропуска возможны разрывы номеров).
7. **Лимит строк**: если количество непустых строк данных больше
   `limits.max_csv_rows` → `ExtractionLimitExceeded`.
8. **Режим `"text"`**:
   - Если `text_column` задан — найти колонку с точно таким именем (после
     `strip`); если её нет → `InvalidFile` с перечислением доступных колонок.
   - Если `text_column is None` — автоподбор:
     1) искать без учёта регистра и пробелов по краям среди заголовков
        кандидатов в порядке приоритета: `email_text`, `text`, `body`,
        `email`, `message`, `content`, `subject`;
     2) если ни один не найден — выбрать колонку с максимальной суммарной
        длиной непустых значений по всем строкам данных (при равенстве —
        самую левую);
     3) если колонок нет — `InvalidFile`.
   - В `ParsedCsv.text_column` записать исходное (как в заголовке) имя
     выбранной колонки; в режиме features — `None`.
   - Для каждой непустой строки создать
     `CsvRecord(row_number=..., email_text=текст ячейки или "", features=None)`.
     Отсутствующая ячейка трактуется как `""`. Лишние колонки игнорировать.
9. **Режим `"features"`**:
   - Требуемые колонки — все 35 имён из
     `backend.features.FEATURE_NAMES` (импортировать константу, не
     дублировать список). Сопоставление по имени после `strip` (точное,
     с учётом регистра). Если каких-то колонок нет → `InvalidFile` со
     списком отсутствующих.
   - Лишние колонки (например, `Email Type`, `id`) игнорировать без ошибки.
   - Каждое значение парсить как число (`float` после `strip`). Пустые,
     нечисловые, `nan`/`inf`, отрицательные значения, а для признаков
     `*_ratio` (см. `backend.features.RATIO_FEATURES`) значения вне `[0, 1]`
     → `InvalidFile` с указанием `row_number` и имени колонки.
   - Создать `CsvRecord(row_number=..., email_text=None,
     features=словарь{имя: float})`. В словаре ровно 35 ключей `FEATURE_NAMES`
     (порядок как в `FEATURE_NAMES`), значения — `float`.
10. `ParsedCsv.mode` равен переданному `mode`; `warnings` — кортеж строк
    (например, про cp1251). В режиме `features` `text_column=None`.
11. Не использовать pandas для разбора CSV (только stdlib + `backend.features`);
    не писать файлы, не ходить в сеть.

## 7. Зависимости

Уже установлены и разрешены к использованию:
- `Pillow` (OCR-изображения, QR);
- `pytesseract`/Tesseract и `pypdfium2` — только косвенно через
  `backend.pdf_parser` (не импортировать напрямую без необходимости);
- `scikit-learn`/модель — не относятся к извлекателям.

Добавить при реализации (согласовав с владельцем `requirements.txt`):
- `zxing-cpp` (предпочтительно) **или** `pyzbar`;
- если выбран `pyzbar`: системный пакет `libzbar0` в `Dockerfile`
  (`apt-get install -y --no-install-recommends libzbar0`), плюс запись в
  `backend/requirements.txt`;
- при выборе `zxing-cpp` системные пакеты не нужны (колесо с бинарником).

Никаких других зависимостей (pandas, requests, python-docx и т.п.) не
добавлять. DOCX и CSV разбираются стандартной библиотекой.

## 8. Фикстуры

Бинарные примеры для ручных и интеграционных проверок — в каталоге
`data/formats/` (создать каталог и файлы; имена и содержимое ниже —
минимальный набор):

| Файл | Содержимое |
| --- | --- |
| `data/formats/sample.docx` | DOCX с двумя абзацами, таблицей 2×2, колонтитулом и гиперссылкой `https://example.com/login` в `word/_rels/document.xml.rels`. |
| `data/formats/sample.png` | PNG с текстом (например, `URGENT: verify your account`) и QR-кодом с payload `https://example.org/verify`. |
| `data/formats/sample.jpg` | JPEG с текстом для OCR и без QR-кодов. |
| `data/formats/sample_text.csv` | UTF-8 с BOM (`utf-8-sig`), запятая, колонки `id,email_text,label`, 2–3 строки данных. |
| `data/formats/sample_cp1251.csv` | Кодировка `cp1251`, разделитель `;`, колонка с русским текстом письма, 2 строки. |
| `data/formats/sample_features.csv` | Заголовок из 35 имён `FEATURE_NAMES` + лишняя колонка `Email Type`, значения удовлетворяют контракту признаков. |

Битые/лимитные случаи (битый ZIP, огромный `file_size`, превышение
`max_image_pixels`, лишние QR, неверные значения признаков) тестами
генерировать в памяти (`io.BytesIO`), а не плодить бинарники.

## 9. Юнит-тесты

Тесты — в `backend/tests/test_extractors_*.py` (отдельно от существующего
`test_pdf.py`, который проверяет сервис/`pdf_parser`). Запуск:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest \
  backend/tests/test_extractors_base.py \
  backend/tests/test_extractors_dispatch.py \
  backend/tests/test_extractors_pdf.py \
  backend/tests/test_extractors_docx.py \
  backend/tests/test_extractors_image.py \
  backend/tests/test_extractors_csv.py -q
```

Обязательный минимум проверок:

### `test_extractors_base.py`
- `ExtractLimits`, `ExtractedDocument`, `CsvRecord`, `ParsedCsv` —
  frozen (изменение поля → `FrozenInstanceError`), значения по умолчанию
  соответствуют § 2.
- Иерархия исключений: все наследники `ExtractError`, а он — `ValueError`.

### `test_extractors_dispatch.py`
- `detect_format`: PDF с ведущими пробелами/переводами строк; PNG/JPEG;
  ZIP с `word/document.xml` → `docx`; обычный ZIP → `None`; битый ZIP →
  `None`; `PK\x03\x04`-мусор → `None`; `report.CSV` → `csv`;
  `report.xlsx` → `None`; `bytearray`/`memoryview`; `str` →
  `TypeError`.
- `extract_document`: неизвестный формат → `UnsupportedFormat`; отсутствующий
  модуль (`sys.modules`/monkeypatch `importlib.import_module`) →
  `ExtractorUnavailable`; модуль без `extract` → `ExtractorUnavailable`;
  функция вернула `dict` → `ExtractionFailed`; успешный вызов возвращает
  `ExtractedDocument` и передаёт `limits`; проверка ленивости (импорт
  `backend.extractors` не тянет `docx`/`image`/`csv`).
- `parse_csv`: отсутствие `backend.extractors.csv` →
  `ExtractorUnavailable`; неверный тип результата → `ExtractionFailed`;
  успешный вызов возвращает `ParsedCsv`, аргументы `mode`, `text_column`,
  `limits` переданы.

### `test_extractors_pdf.py`
- Подменить `backend.pdf_parser.extract_text` и проверить, что адаптер
  передан все параметры из `ExtractLimits` (`max_pages`, `max_chars`,
  `dpi`, `force_ocr=False`, `language`, `timeout`, `tesseract_cmd`).
- Для каждой ошибки `pdf_parser` проверить итоговый класс из § 5.
- OCR-предупреждение при `ocr_pages>0`, предупреждение о пустом тексте при
  пустом/пробельном `text`, отсутствие предупреждений для обычного
  текстового PDF.
- Поля результата: `format="pdf"`, `pages`, `text_pages`, `ocr_pages`,
  `qr_payloads=()`.

### `test_extractors_docx.py`
- Реальный `sample.docx` (или собранный в памяти минимальный DOCX):
  извлекаются абзацы, таблица, колонтитул и URL гиперссылки.
- Гиперссылка с пустым видимым текстом выводит URL; отсутствие
  `word/_rels/document.xml.rels` не ошибка.
- Битый ZIP / ZIP без `word/document.xml` / битый XML → `InvalidFile`.
- ZIP-bomb: сумма `file_size` больше `max_docx_uncompressed_bytes` →
  `ExtractionLimitExceeded` (без реальной распаковки).
- Превышение `max_bytes` и `max_chars` → `FileTooLarge`.
- Пустой документ → пустой `text` и предупреждение, не ошибка.
- `format="docx"`, `pages/text_pages/ocr_pages is None`, `qr_payloads=()`.

### `test_extractors_image.py`
- Реальный PNG/JPEG (или сгенерированный Pillow): OCR подменён
  (monkeypatch `backend.pdf_parser.ocr_image`), проверены аргументы
  `language`, `timeout`, `tesseract_cmd`.
- PNG с QR: payload в `qr_payloads` и в `text`, дубликаты удалены, порядок
  сохранён; отсутствие QR → `qr_payloads=()` без ошибки.
- `len(payload) > max_qr_payload_chars` → `ExtractionLimitExceeded`.
- `width*height > max_image_pixels` → `ExtractionLimitExceeded` до/без
  полного декодирования.
- Битые байты → `InvalidFile`; превышение `max_bytes` → `FileTooLarge`;
  превышение `max_chars` → `FileTooLarge`.
- `OcrUnavailable` → `ExtractorUnavailable`, `OcrFailed` →
  `ExtractionFailed`.
- `format` равен `"png"`/`"jpg"`, `pages=1`, `text_pages=0`, `ocr_pages=1`.

### `test_extractors_csv.py`
- `utf-8-sig` и `cp1251`, разделители `,`, `;`, табуляция; кавычки и
  переносы строк в кавычках.
- Автоподбор колонки в режиме `text` (по кандидату и по максимальной длине),
  явный `text_column`, отсутствующая колонка → `InvalidFile`;
  `ParsedCsv.text_column` заполнен.
- `row_number` 1-based без заголовка; пропуск пустых строк не сдвигает
  физическую нумерацию.
- Превышение `max_csv_rows` → `ExtractionLimitExceeded`; `max_bytes`/
  `max_chars` → `FileTooLarge`.
- Режим `features`: все 35 колонок, лишние игнорируются, значения `float`,
  отсутствие колонки/нечисловое значение/отрицательное/`nan`/отношение > 1 →
  `InvalidFile`; `email_text is None`, `text_column is None`.
- Пустой файл/битый CSV → `InvalidFile`; только заголовок — пустые
  `records`.

### `test_extractors_pdf.py` и существующие тесты
- Не менять `backend/tests/test_pdf.py`; он должен продолжать проходить,
  поскольку `backend/pdf_parser.py` и `backend/service.py` не изменяются.

## 10. Ожидаемые результаты и критерии приёмки

| Сценарий | Ожидаемый результат |
| --- | --- |
| `detect_format(b"%PDF-1.7...")` | `"pdf"` |
| `detect_format(b"  \n%PDF-1.4...")` | `"pdf"` |
| PNG/JPEG сигнатуры | `"png"` / `"jpg"` |
| ZIP с `word/document.xml` | `"docx"` |
| Обычный ZIP или битый ZIP | `None` |
| `detect_format(data, "MAIL.CSV")` | `"csv"` |
| `detect_format(b"...", "file.txt")` | `None` |
| `extract_document` для `pdf/docx/png/jpg` | `ExtractedDocument`; тяжёлые модули импортируются лениво |
| `extract_document` для `csv`/неизвестного формата | `UnsupportedFormat` |
| Нет модуля/атрибута `extract` или `parse_csv` | `ExtractorUnavailable` |
| Извлекатель вернул не тот тип | `ExtractionFailed` |
| DOCX с таблицей, колонтитулом, гиперссылкой | Текст содержит содержимое таблицы, колонтитула и URL гиперссылки; `pages/text_pages/ocr_pages is None` |
| DOCX zip-bomb | `ExtractionLimitExceeded` до распаковки |
| PNG с QR и текстом | OCR-текст + payload в `text`, payload в `qr_payloads`, `format="png"`, `pages=1`, `text_pages=0`, `ocr_pages=1` |
| JPEG без QR | OCR-текст, `qr_payloads=()`, `format="jpg"` |
| QR-декодер отсутствует | `ExtractorUnavailable` |
| CSV `text` | `ParsedCsv(records=..., mode="text", text_column="...")`, `CsvRecord.email_text` заполнен, `features is None` |
| CSV `features` | ровно 35 признаков в `features`, `email_text is None`, лишние колонки проигнорированы, `text_column is None` |
| Некорректные данные/заголовок/значения CSV | `InvalidFile` |
| Превышение лимитов | Соответствующее `FileTooLarge`/`ExtractionLimitExceeded` |

Критерии приёмки:

1. Все сигнатуры, поля и исключения из § 2–5 совпадают с существующим кодом
   `base.py`/`dispatch.py`/`pdf.py`; `backend/pdf_parser.py` не изменён.
2. `python3 -m compileall backend/extractors backend/config.py backend/errors.py`
   завершается без ошибок.
3. Все тесты `backend/tests/test_extractors_*.py` проходят командой из § 9
   (с `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`), существующие тесты
   `backend/tests/test_pdf.py` проходят без изменений.
4. Нет сетевых вызовов, импортов FastAPI/Pydantic и записи файлов на диск;
   тяжёлые зависимости импортируются лениво.
5. Все сообщения ошибок и предупреждений — на русском; исключения
   соответствуют таблице § 2; `ExtractLimits` соблюдаются.
6. `backend/extractors/__init__.py` не импортирует `docx.py`, `image.py`,
   `qr.py`, `csv.py` и тяжёлые библиотеки; импорт пакета быстрый и не падает
   без опциональных зависимостей.
