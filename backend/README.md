# PhishNet - backend сервиса обнаружения фишинговых писем

FastAPI-сервис для проверки одного письма, пакета писем, PDF-файлов, других
документов (DOCX, PNG, JPEG) и CSV. Принимает готовый вектор из 35 числовых
признаков, сырой текст письма (включая MIME и HTML), PDF (текстовый слой или
OCR), файлы через извлекатели или CSV; возвращает вердикт, вероятность фишинга,
порог и объяснение вклада признаков. Модель обучается офлайн, сервис только
загружает готовый артефакт и не делает сетевых вызовов во время инференса.

## Что сделано

- ML-конвейер: загрузка датасета, проверка контракта, дедупликация,
  стратифицированное разбиение 70/15/15, обучение и сравнение пяти моделей,
  выбор лучшей по validation PR-AUC, подбор порога по F1, сохранение артефакта
  и отчёта.
- Производственная модель: XGBoost, порог 0.4609, артефакт
  `models/phishing_model.joblib` размером 338 КБ.
- FastAPI-сервис: `POST /check`, `POST /batch`, `POST /check/pdf`,
  `POST /check/files`, `POST /check/csv`, `GET /health`, `GET /status`, Swagger
  `/docs` и OpenAPI `/openapi.json`.
- Режимы входа: 35 готовых признаков, сырой текст письма в `email_text`
  (содержимое `.eml`/HTML передаётся строкой) и один или несколько PDF-файлов
  через `POST /check/pdf` в `multipart/form-data`. Для PDF используется
  текстовый слой, а сканированные страницы распознаются OCR (Tesseract);
  распознанный текст проходит тот же конвейер признаков и модели.
- Проверка произвольных файлов и CSV: `POST /check/files` принимает PDF, DOCX,
  PNG и JPEG через пакет `backend/extractors` (ленивые извлекатели, QR-коды,
  OCR-предупреждения), `POST /check/csv` классифицирует строки CSV в режимах
  `text` и `features`. Подключаемые модули (`docx.py`, `image.py`, `qr.py`,
  `csv.py`) описаны в [ТЗ `backend/extractors/README.md`](extractors/README.md).
- Загрузка модели при старте, деградированный режим без артефакта, лимиты
  размера письма, пакета, PDF, файлов и CSV, русские тексты ошибок без
  трассировок.
- Объяснение прогноза: окклюзия каждого признака относительно тренировочной
  медианы, до `top_k` наиболее значимых вкладов.
- Интеграция с частью №1: `backend/features.py` использует
  `src/extract_features.extract_features` и проверяет, что экстрактор вернул
  ровно 35 канонических признаков.
- Тесты: 100 pytest-тестов на контракт признаков, модель, обучение, HTTP-слой,
  PDF/OCR, извлечение файлов и CSV; API-тесты работают с реальным артефактом и
  реальными строками датасета.
- Материалы для ручной проверки: `backend/samples/` с `.eml`-письмами,
  отправкой письма и PDF, сквозной проверкой тестовой выборки через `/batch`.

### Ключевые результаты

| Параметр | Значение |
| --- | --- |
| Исходный датасет | 17 512 строк, 35 признаков |
| После дедупликации | 17 051 строка |
| Разбиение train / val / test | 11 935 / 2 558 / 2 558 |
| Сравнено моделей | 5 |
| Выбранная модель | `xgboost` |
| Порог решения | 0.4609 |
| Accuracy на тесте | 0.8788 |
| Precision на тесте | 0.8428 |
| Recall на тесте | 0.8286 |
| F1 на тесте | 0.8356 |
| ROC-AUC на тесте | 0.9403 |
| PR-AUC на тесте | 0.9177 |
| Размер артефакта | 338 КБ |
| Тесты | 100 (99 passed, 1 skipped) |

Полная таблица сравнения кандидатов - в
[`models/metrics.md`](../models/metrics.md).

## Архитектура

```text
клиент
  │  HTTP JSON или multipart
  ▼
backend/api.py (FastAPI, маршруты, валидация схем, доменные ошибки)
  │
  ▼
backend/service.py (DetectorService: состояние модели, лимиты, счётчики)
  ├── features = {}      → backend/features.py: validate_features
  ├── email_text         → backend/email_parser.py: parse_email_text
  │                        → backend/features.py: features_from_text
  ├── pdf_files          → backend/pdf_parser.py: текстовый слой или OCR
  │                        → backend/features.py: features_from_text
  ├── files              → backend/extractors/dispatch.py: detect_format,
  │                        extract_document (pdf.py, docx.py, image.py)
  │                        → backend/features.py: features_from_text
  ├── csv                → backend/extractors/dispatch.py: parse_csv
  │                        (backend/extractors/csv.py)
  └── ModelBundle.check  → sklearn pipeline + порог + окклюзионное объяснение
```

| Модуль | Назначение |
| --- | --- |
| `backend/config.py` | `Settings`: настройки из переменных окружения `PHISHNET_*`. |
| `backend/errors.py` | Доменные исключения с HTTP-статусом и кодом ошибки. |
| `backend/schemas.py` | Pydantic-схемы запросов и ответов, OpenAPI-описания. |
| `backend/service.py` | Загрузка модели, деградированный режим, инференс, счётчики. |
| `backend/api.py` | `create_app`, маршруты, обработчики ошибок, OpenAPI. |
| `backend/main.py` | Запуск uvicorn через `python -m backend.main`. |
| `backend/features.py` | Замороженный контракт 35 признаков и извлечение из текста. |
| `backend/email_parser.py` | Разбор MIME/HTML в обычный текст без исполнения скриптов. |
| `backend/pdf_parser.py` | PDF в текст: текстовый слой и OCR сканированных страниц (Tesseract). |
| `backend/extractors/` | Контракт и диспетчер извлечения (`base.py`, `dispatch.py`), PDF-адаптер `pdf.py` и подключаемые модули `docx.py`, `image.py`, `qr.py`, `csv.py`; ТЗ - [extractors/README.md](extractors/README.md). |
| `backend/model_store.py` | Загрузка и проверка пакета модели, `Prediction`. |
| `backend/ml/train.py` | Офлайн-обучение кандидатов и запись артефактов. |
| `models/phishing_model.joblib` | Производственный артефакт модели, создаётся обучением. |
| `models/metrics.md` | Отчёт обучения и итоговые метрики. |

Модуль `backend/ml/*` используется только обучением. HTTP-слой импортирует
`backend.features`, `backend.email_parser`, `backend.pdf_parser`,
`backend.extractors` и `backend.model_store` строго по их публичным интерфейсам.

### Как работает проверка

1. Клиент отправляет JSON в `POST /check`: либо `features` с 35 признаками,
   либо `email_text` с содержимым `.eml`/HTML.
2. Схема Pydantic проверяет, что передан ровно один источник данных, а `top_k`
   находится в диапазоне `1..20`.
3. Для `features` выполняется `validate_features`: проверка состава, порядка,
   конечности, неотрицательности и диапазонов `*_ratio`.
4. Для `email_text` выполняется `parse_email_text`: MIME декодируется
   стандартной библиотекой, HTML очищается BeautifulSoup, скрипты и стили
   удаляются. Затем `features_from_text` вызывает
   `src/extract_features.extract_features` и проверяет контракт.
5. `ModelBundle.check` строит DataFrame с точным порядком колонок, получает
   вероятность фишинга и сравнивает её с порогом модели.
6. Если запрошено объяснение, каждый признак по очереди заменяется на
   тренировочную медиану; разность вероятностей показывает вклад признака.
7. API возвращает вердикт, score, порог, confidence, версию модели,
   объяснения и предупреждения.

Пакетный режим `POST /batch` выполняет те же шаги для списка писем, прерывается
на первой ошибке и указывает индекс проблемного элемента `items[N]`.

Проверка PDF `POST /check/pdf` принимает один или несколько файлов. Для каждого
документа проверяются сигнатура и лимиты, затем извлекается текст: страницы с
текстовым слоем читаются напрямую, а страницы без текста рендерятся в
изображение (200 DPI) и распознаются Tesseract. Полученный текст проходит тот же
путь `features_from_text` → `ModelBundle.check`. Ответ содержит результат
`/check` для каждого файла и статистику: `pages`, `text_pages`, `ocr_pages`,
`text_chars`. Ошибка в одном файле прерывает запрос, а имя файла попадает в
сообщение об ошибке.

Проверка файлов `POST /check/files` определяет формат по сигнатуре и имени
(`dispatch.detect_format`), затем лениво вызывает извлекатель через
`dispatch.extract_document`. PDF идёт через встроенный адаптер `pdf.py` поверх
`backend/pdf_parser.py`, а DOCX и изображения — через подключаемые модули
`docx.py` и `image.py`; извлечённые текст, QR-коды и предупреждения попадают в
ответ, а текст проходит тот же путь признаков и модели. CSV через этот маршрут
намеренно отклоняется с подсказкой использовать `/check/csv`.
`POST /check/csv` вызывает `dispatch.parse_csv` (модуль `csv.py`) и
классифицирует каждую строку в режиме `text` (текст письма из колонки) или
`features` (готовый вектор из 35 признаков); ошибка строки содержит её номер
`Строка N`. Контракт подключаемых извлекателей зафиксирован в
[ТЗ `backend/extractors/README.md`](extractors/README.md).

### Извлечение содержимого файлов

| Модуль | Назначение |
| --- | --- |
| `docx.py` | Извлечение текста, таблиц, колонтитулов и гиперссылок из DOCX. |
| `image.py` | Обработка PNG и JPEG, подготовка изображения и распознавание текста через OCR. |
| `qr.py` | Распознавание QR-кодов, удаление повторяющихся значений и контроль длины содержимого. |
| `csv.py` | Чтение CSV в режимах `text` и `features`, определение кодировки и разделителя, валидация данных. |

Для обработки DOCX и CSV используется стандартная библиотека Python.
Для изображений используется Pillow, для OCR — существующий
модуль `pdf_parser.py`, для QR-кодов — `zxing-cpp==3.1.1`.

Извлекатели работают с файлами в памяти, не переходят по ссылкам
и не выполняют сетевые запросы. Проверяются размеры файлов,
распакованных DOCX, изображений, извлечённого текста,
QR-кодов и количество строк CSV.

## Контракт признаков

Источник истины - `FEATURE_NAMES` в `backend/features.py`. Вектор должен
содержать ровно 35 ключей в следующем порядке; посторонние и отсутствующие
ключи отклоняются с HTTP 422. Все значения конечные и неотрицательные,
признаки-отношения (`*_ratio`) лежат в `[0, 1]`.

```text
char_count
word_count
line_count
empty_line_count
avg_word_length
unique_word_ratio
digit_count
digit_ratio
uppercase_count
uppercase_ratio
exclamation_count
exclamation_per_100_words
question_count
question_per_100_words
url_count
url_char_count
avg_url_length
url_per_100_words
url_char_ratio
email_address_count
email_per_100_words
total_keyword_count
total_keyword_per_100_words
urgency_keyword_count
urgency_keyword_per_100_words
verification_keyword_count
verification_keyword_per_100_words
credentials_keyword_count
credentials_keyword_per_100_words
financial_keyword_count
financial_keyword_per_100_words
threat_keyword_count
threat_keyword_per_100_words
reward_keyword_count
reward_keyword_per_100_words
```

Метка датасета - `Email Type`: `Phishing Email` считается положительным
классом, `Safe Email` - отрицательным. Офлайн-экстрактор `src/extract_features.py`
приводит сырой текст к этому же контракту; путь к проекту не передаётся из
запроса.

## Запуск

Требуется Python 3.10 или новее. Версии зависимостей зафиксированы в
`backend/requirements.txt`; проверенный минимум - Python 3.10.22. Команды
выполняются из корня репозитория.

### Conda

```bash
conda env create -f backend/environment.yml
conda activate phishnet
python -m pip install -U pip
python -m pip install -r backend/requirements-dev.txt
python -m backend.main
```

Если окружение `phishnet` уже создано, достаточно `conda activate phishnet`.
Для обновления существующего окружения:

```bash
conda env update -n phishnet -f backend/environment.yml
python -m pip install -r backend/requirements-dev.txt
```

### venv

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -r backend/requirements-dev.txt
python -m backend.main
```

`python -m backend.main` запускает uvicorn на `127.0.0.1:8000` по умолчанию.
Альтернативный запуск с модульным приложением:

```bash
uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Для проверки PDF нужен установленный Tesseract с языковыми пакетами (`eng`, при
необходимости `rus`); в Docker-образе он уже есть. Если бинарник не в `PATH`,
путь задаётся переменной `PHISHNET_TESSERACT_CMD`.

Swagger UI доступен по `/docs`, ReDoc - по `/redoc`, схема - по
`/openapi.json`. Приложение собирается без загруженной модели: в этом случае
`/health` и `/status` отвечают 200 в деградированном режиме, а `/check` и
`/batch` - 503.

### Переменные окружения

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `PHISHNET_MODEL_PATH` | `<корень>/models/phishing_model.joblib` | Путь к пакету модели. |
| `PHISHNET_MAX_EMAIL_CHARS` | `200000` | Максимум символов в `email_text`; больше - HTTP 413. |
| `PHISHNET_MAX_BATCH_SIZE` | `500` | Максимум элементов в `items`; больше - HTTP 422. |
| `PHISHNET_TOP_K` | `5` | Число объяснений, если `top_k` не передан в запросе. |
| `PHISHNET_LOG_LEVEL` | `INFO` | Уровень логирования uvicorn. |
| `PHISHNET_HOST` | `127.0.0.1` | Хост для `python -m backend.main`. |
| `PHISHNET_PORT` | `8000` | Порт для `python -m backend.main`. |
| `PHISHNET_MAX_PDF_BYTES` | `10485760` | Максимум байт на один PDF; больше - HTTP 413. |
| `PHISHNET_MAX_PDF_FILES` | `10` | Максимум PDF-файлов в запросе; больше - HTTP 422. |
| `PHISHNET_MAX_PDF_PAGES` | `20` | Максимум страниц в одном PDF; больше - HTTP 422. |
| `PHISHNET_PDF_DPI` | `200` | DPI рендеринга страниц для OCR. |
| `PHISHNET_OCR_LANG` | `eng+rus` | Языки Tesseract через `+`; недоступные отбрасываются. |
| `PHISHNET_OCR_TIMEOUT` | `60` | Таймаут OCR на страницу, секунды. |
| `PHISHNET_PDF_FORCE_OCR` | `false` | Распознавать OCR все страницы, даже с текстовым слоем. |
| `PHISHNET_TESSERACT_CMD` | не задано | Путь к бинарнику tesseract, если его нет в `PATH`. |
| `PHISHNET_MAX_FILE_BYTES` | `10485760` | Максимум байт на один файл `/check/files` или `/check/csv`; больше - HTTP 413. |
| `PHISHNET_MAX_FILES` | `10` | Максимум файлов в одном запросе `/check/files`; больше - HTTP 422. |
| `PHISHNET_MAX_IMAGE_PIXELS` | `25000000` | Максимум пикселей изображения PNG/JPEG. |
| `PHISHNET_MAX_DOCX_UNCOMPRESSED_BYTES` | `52428800` | Максимум распакованного размера DOCX. |
| `PHISHNET_MAX_CSV_ROWS` | `500` | Максимум строк данных CSV; больше - HTTP 422. |
| `PHISHNET_MAX_QR_PAYLOAD_CHARS` | `4096` | Максимум длины содержимого QR-кода. |

## API

Базовый адрес в примерах: `http://127.0.0.1:8000`.

| Метод | Путь | Назначение |
| --- | --- | --- |
| `GET` | `/health` | Liveness: всегда 200, если процесс жив. |
| `GET` | `/status` | Готовность, метаданные модели, лимиты, счётчики. |
| `POST` | `/check` | Проверка одного письма. |
| `POST` | `/batch` | Проверка пакета писем. |
| `POST` | `/check/pdf` | Проверка одного или нескольких PDF (текстовый слой или OCR). |
| `POST` | `/check/files` | Проверка файлов PDF, DOCX, PNG, JPEG через извлекатели. |
| `POST` | `/check/csv` | Проверка строк CSV в режимах `text` или `features`. |

### `POST /check`: готовые признаки

В запросе передаётся ровно одно из полей `features` или `email_text`. Пример
вектора взят из датасета; значения можно заменить своими, сохраняя все 35
ключей.

```bash
curl -sS http://127.0.0.1:8000/check \
  -H 'Content-Type: application/json' \
  -d '{
    "features": {
      "char_count": 1030.0,
      "word_count": 180.0,
      "line_count": 1.0,
      "empty_line_count": 0.0,
      "avg_word_length": 4.111111111111111,
      "unique_word_ratio": 0.6222222222222222,
      "digit_count": 9.0,
      "digit_ratio": 0.0087378640776699,
      "uppercase_count": 0.0,
      "uppercase_ratio": 0.0,
      "exclamation_count": 2.0,
      "exclamation_per_100_words": 1.1111111111111112,
      "question_count": 0.0,
      "question_per_100_words": 0.0,
      "url_count": 0.0,
      "url_char_count": 0.0,
      "avg_url_length": 0.0,
      "url_per_100_words": 0.0,
      "url_char_ratio": 0.0,
      "email_address_count": 0.0,
      "email_per_100_words": 0.0,
      "total_keyword_count": 0.0,
      "total_keyword_per_100_words": 0.0,
      "urgency_keyword_count": 0.0,
      "urgency_keyword_per_100_words": 0.0,
      "verification_keyword_count": 0.0,
      "verification_keyword_per_100_words": 0.0,
      "credentials_keyword_count": 0.0,
      "credentials_keyword_per_100_words": 0.0,
      "financial_keyword_count": 0.0,
      "financial_keyword_per_100_words": 0.0,
      "threat_keyword_count": 0.0,
      "threat_keyword_per_100_words": 0.0,
      "reward_keyword_count": 0.0,
      "reward_keyword_per_100_words": 0.0
    },
    "include_explanation": true,
    "top_k": 5
  }'
```

### `POST /check`: сырой текст письма

Заголовки MIME необязательны. Тема включается в анализируемый текст, HTML
очищается, скрипты и стили не исполняются.

```bash
curl -sS http://127.0.0.1:8000/check \
  -H 'Content-Type: application/json' \
  -d '{
    "email_text": "From: security@example.com\nSubject: Account verification\n\nURGENT: verify your password at http://example.com/login immediately.",
    "include_explanation": false
  }'
```

### `POST /batch`

```bash
curl -sS http://127.0.0.1:8000/batch \
  -H 'Content-Type: application/json' \
  -d '{
    "items": [
      {"email_text": "Subject: Hello\n\nОбычное письмо без ссылок."},
      {"email_text": "Subject: Urgent\n\nConfirm your credentials at http://example.com/verify!"}
    ]
  }'
```

Пакет обрабатывается последовательно и прерывается на первой ошибке. Ответ
422/413 содержит индекс проблемного элемента `items[N]`. Каждый элемент может
задавать собственные `include_explanation` и `top_k`; значение `top_k` по
умолчанию берётся из `PHISHNET_TOP_K`.

### `POST /check/pdf`

Multipart-загрузка одного или нескольких PDF. Поле `files` повторяется для
каждого файла; `include_explanation`, `top_k` и `force_ocr` передаются как поля
формы.

```bash
curl -sS http://127.0.0.1:8000/check/pdf \
  -F "files=@scan1.pdf" \
  -F "files=@scan2.pdf" \
  -F "include_explanation=true" \
  -F "top_k=5"
```

Ответ: `results` (по одному элементу на файл), `total`, `phishing_count`,
`safe_count`, `elapsed_ms`. Элемент результата: `filename`, `pages`,
`text_pages`, `ocr_pages`, `text_chars` и `result` с полями ответа `/check`.

Если `force_ocr=false` (по умолчанию), OCR применяется только к страницам без
текстового слоя. Лимиты: 10 файлов, 10 МБ на файл, 20 страниц и 200000 символов
распознанного текста.

В OpenAPI поле `files` описано как `type: string, format: binary`, поэтому
Swagger UI показывает выбор файлов, а не поле ввода строки.

### `POST /check/files`

Multipart-загрузка одного или нескольких файлов. Поле `files` можно повторять;
`include_explanation` и `top_k` передаются как поля формы.

```bash
curl -sS http://127.0.0.1:8000/check/files \
  -F "files=@scan.pdf" \
  -F "files=@scan.png" \
  -F "include_explanation=true" \
  -F "top_k=5"
```

Поддерживаются PDF, DOCX, PNG и JPEG; формат определяется по сигнатуре и имени.
Текст извлекается через пакет `backend/extractors`: PDF — встроенным адаптером
`pdf.py` поверх `backend/pdf_parser.py`, DOCX и изображения — подключаемыми
модулями `docx.py` и `image.py`; для изображений доступны OCR-предупреждения и
список `qr_payloads`. CSV-файл в этом маршруте возвращает 422
`unsupported_format` с указанием использовать `/check/csv`.

Ответ `FileBatchResponse`: `results` (по одному элементу на файл в порядке
загрузки), `total`, `phishing_count`, `safe_count`, `elapsed_ms`. Элемент
`results` (`FileDocumentResult`): `filename`, `format`, `text_chars`, `pages`,
`text_pages`, `ocr_pages`, `qr_payloads`, `result` — ответ формата `/check`.
Ошибка в одном файле прерывает запрос, имя файла входит в сообщение.

Лимиты: до `PHISHNET_MAX_FILES` файлов в запросе, `PHISHNET_MAX_FILE_BYTES` на
файл, `PHISHNET_MAX_EMAIL_CHARS` символов извлечённого текста, а также
`PHISHNET_MAX_IMAGE_PIXELS` и `PHISHNET_MAX_DOCX_UNCOMPRESSED_BYTES` для
защиты извлекателей.

### `POST /check/csv`

Multipart-загрузка CSV в поле `file`. Режим задаётся полем формы `mode`:
`text` (по умолчанию) — классифицируется текст письма из колонки
`text_column`, `features` — готовые 35 признаков из колонок файла. Также
принимаются `include_explanation` и `top_k`.

```bash
curl -sS http://127.0.0.1:8000/check/csv \
  -F "file=@messages.csv" \
  -F "mode=text" \
  -F "text_column=body" \
  -F "include_explanation=false"
```

Ответ `CsvBatchResponse` расширяет ответ `/batch`: `results` (по элементу
`/check` на строку), `total`, `phishing_count`, `safe_count`, `elapsed_ms`, а
также `warnings`, `mode` и `text_column`. Ошибка в строке прерывает запрос и
содержит её номер `Строка N`. Лимиты: `PHISHNET_MAX_FILE_BYTES` на файл,
`PHISHNET_MAX_CSV_ROWS` строк данных (дополнительно ограничено
`PHISHNET_MAX_BATCH_SIZE`).

### `GET /health`

```bash
curl -sS http://127.0.0.1:8000/health
```

При загруженной модели:

```json
{"status": "ok", "ready": true, "model_loaded": true}
```

При недоступной модели статус 200 сохраняется, поля становятся
`{"status": "degraded", "ready": false, "model_loaded": false}`.

### `GET /status`

```bash
curl -sS http://127.0.0.1:8000/status
```

Ответ содержит `status`, `ready`, `model_loaded`, `model_path`, сводку
метаданных (`model_name`, `model_version`, `threshold`, `feature_count`,
`trained_at`, `dataset_sha256`, `dataset_rows`, `label_distribution`,
`sklearn_version`, `python_version`), `uptime_seconds`, `started_at`,
`limits`, `counters` и `load_error`. Среди счётчиков есть
`file_requests_total`, `file_documents_total` и `csv_requests_total`. При
отсутствии модели возвращается 200, `ready=false`, а `load_error` содержит
причину.

### Формат ответа `/check`

| Поле | Тип | Описание |
| --- | --- | --- |
| `verdict` | `"phishing"` \| `"safe"` | Итоговый вердикт. |
| `is_phishing` | boolean | Флаг фишинга. |
| `score` | number | Вероятность фишинга в `[0, 1]`. |
| `threshold` | number | Порог модели, с которым сравнивался `score`. |
| `confidence` | number | `score` для фишинга, иначе `1 - score`. |
| `model_version` | string | Версия загруженного артефакта. |
| `explanations` | array | До `top_k` вкладов, отсортированных по модулю вклада. |
| `warnings` | array | Предупреждения, например об очистке HTML или пустом теле. |

Элемент `explanations`: `name`, `value`, `baseline`, `contribution`,
`direction` (`increases_phishing_risk` или `decreases_phishing_risk`).
`contribution` - разность вероятности фишинга и вероятности после замены
признака на тренировочную медиану (`baseline`).

Ответ `/batch`: `results` (в порядке `items`), `total`, `phishing_count`,
`safe_count`, `elapsed_ms`.

### Ошибки

| Статус | `code` | Причина |
| --- | --- | --- |
| 413 | `email_too_large` | Длина `email_text` больше `PHISHNET_MAX_EMAIL_CHARS`. |
| 413 | `pdf_too_large` | PDF больше `PHISHNET_MAX_PDF_BYTES` или текст длиннее лимита. |
| 413 | `file_too_large` | Файл `/check/files` или CSV больше `PHISHNET_MAX_FILE_BYTES` либо извлечённый текст длиннее лимита. |
| 422 | `validation_error` | Нарушена схема запроса, оба/ни один источник данных, `top_k` вне `1..20`. |
| 422 | `invalid_features` | Набор признаков (в том числе в строке CSV) не соответствует контракту. |
| 422 | `invalid_request` | Например, размер пакета или число строк CSV больше лимита. |
| 422 | `feature_extraction_error` | Экстрактор не смог обработать текст. |
| 422 | `invalid_pdf` | Не PDF, повреждён, защищён паролем или превышен лимит страниц. |
| 422 | `too_many_files` | Больше файлов, чем `PHISHNET_MAX_FILES` (`/check/files`) или `PHISHNET_MAX_PDF_FILES` (`/check/pdf`). |
| 422 | `unsupported_format` | Формат файла не распознан или не поддерживается; CSV отправлен в `/check/files`. |
| 422 | `invalid_file` | Файл повреждён, не соответствует формату, CSV пуст или не содержит обязательных данных. |
| 422 | `extraction_failed` | Внутренняя ошибка извлечения файла. |
| 422 | `ocr_failed` | OCR не смог обработать страницу. |
| 503 | `model_unavailable` | Модель не загружена или несовместима с контрактом. |
| 503 | `feature_extraction_unavailable` | Модуль `src.extract_features` недоступен. |
| 503 | `pdf_unavailable` | Не установлена библиотека `pypdfium2`. |
| 503 | `ocr_unavailable` | Нет `pytesseract` или бинарника `tesseract`. |
| 503 | `extractor_unavailable` | Модуль извлекателя или его зависимость (Pillow, QR-декодер, OCR) недоступны. |

Доменные ошибки имеют вид `{"detail": "...", "code": "..."}`. Ошибки
Pydantic возвращают `{"detail": [{"loc": [...], "msg": "...", "type": "..."}],
"code": "validation_error", "message": "..."}`; для пакета путь содержит
индекс элемента. Трассировки стека клиенту не отдаются.

## Обучение

Обучение выполняет отдельный офлайн-скрипт и не запускается внутри API:

```bash
python -m backend.ml.train \
  --features data/processed/emails_features.csv \
  --output models \
  --seed 42
```

Скрипт создаёт `models/phishing_model.joblib`, `models/metrics.json` и
`models/metrics.md`. Сводка метрик приведена выше в разделе «Ключевые
результаты», полная таблица сравнения кандидатов - в
[`models/metrics.md`](../models/metrics.md). Артефакт проверяется при загрузке
на схему, порядок признаков, порог, baseline и обязательные метаданные.

## Тесты

```bash
pip install -r backend/requirements-dev.txt
python -m pytest backend/tests -q
python -m pytest backend/tests/test_api.py -q
```

Если в окружении установлены сторонние pytest-плагины, ломающиеся при
автозагрузке, отключите её для прогона проекта:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest backend/tests -q
```

Тесты API работают с реальным артефактом и реальными строками
`data/processed/emails_features.csv`. Если артефакта нет, тесты падают с
понятным сообщением, а не пропускаются: сначала выполните обучение. Сетевые
вызовы в тестах не используются, клиент создаётся через `TestClient` с
запущенным lifespan.

Тесты PDF не требуют установленного Tesseract: разбор подменяется, поэтому
проверяются маршрут, лимиты и отображение ошибок. Если `pypdfium2` не
установлен, отдельный тест проверяет, что сервис отвечает 503
`pdf_unavailable`, а не падает при старте; если установлен, дополнительно
выполняется сквозной тест с настоящим PDF и текстовым слоем. Тесты
`test_file_formats.py` аналогично подменяют извлекатель документов и парсер CSV,
поэтому не зависят от установленных Pillow, QR-декодера и модулей коллеги.

Модульные тесты пакета извлекателей:

| Файл | Что проверяет |
| --- | --- |
| `test_extractors_base.py` | Контракты данных и исключения. |
| `test_extractors_dispatch.py` | Определение форматов и маршрутизация. |
| `test_extractors_pdf.py` | PDF-адаптер и обработка ошибок. |
| `test_extractors_docx.py` | Извлечение содержимого DOCX и лимиты. |
| `test_extractors_image.py` | Обработка изображений, OCR и QR-кодов. |
| `test_extractors_csv.py` | Кодировки, разделители, режимы CSV и валидация. |

В тестах извлекателей OCR подменяется, поэтому установка
Tesseract для их выполнения не требуется.

## Материалы для проверки

В `backend/samples/` лежат готовые данные и скрипты:

| Файл | Назначение |
| --- | --- |
| `safe_email.eml` | Безопасное письмо для проверки ветки `safe`. |
| `phishing_email.eml` | HTML-фишинг с требованием подтвердить пароль. |
| `phishing_multipart.eml` | MIME `multipart/alternative` с текстовой и HTML-частями. |
| `send_email.py` | Отправить один `.eml` в `/check`. |
| `send_pdf.py` | Отправить один или несколько PDF в `/check/pdf`. |
| `evaluate_dataset.py` | Прогнать отложенную тестовую выборку через `/batch` и посчитать метрики. |
| `README.md` | Команды и ожидаемые результаты. |

Примеры:

```bash
python backend/samples/send_email.py backend/samples/phishing_email.eml
python backend/samples/send_pdf.py scan1.pdf scan2.pdf
python backend/samples/evaluate_dataset.py --limit 500
python backend/samples/evaluate_dataset.py --limit 0 --batch-size 500
```

`evaluate_dataset.py` использует то же разбиение и `seed=42`, что и обучение,
поэтому на `--limit 0` метрики совпадают с `models/metrics.md`.

## Ограничения и безопасность

- `email_text` ограничен `PHISHNET_MAX_EMAIL_CHARS` (200000 символов),
  превышение - 413; пакет ограничен `PHISHNET_MAX_BATCH_SIZE` (500), `top_k` -
  диапазоном `1..20`.
- PDF ограничен `PHISHNET_MAX_PDF_FILES` (10) файлами, `PHISHNET_MAX_PDF_BYTES`
  (10 МБ) на файл и `PHISHNET_MAX_PDF_PAGES` (20) страницами; распознанный
  текст ограничен `PHISHNET_MAX_EMAIL_CHARS`. Для OCR нужен Tesseract с
  языковыми пакетами; качество зависит от скана, рукописный текст и таблицы
  распознаются плохо.
- Файлы `/check/files` и `/check/csv` ограничены `PHISHNET_MAX_FILES` (10),
  `PHISHNET_MAX_FILE_BYTES` (10 МБ), `PHISHNET_MAX_CSV_ROWS` (500),
  `PHISHNET_MAX_IMAGE_PIXELS` (25 млн), `PHISHNET_MAX_DOCX_UNCOMPRESSED_BYTES`
  (50 МБ) и `PHISHNET_MAX_QR_PAYLOAD_CHARS` (4096); извлечённый текст также
  ограничен `PHISHNET_MAX_EMAIL_CHARS`. Извлекатели работают в памяти и не
  сохраняют файлы на диск.
- PDF-файлы не сохраняются на диск: читаются в память, рендеринг страниц и OCR
  выполняются в процессе сервиса. Разбор PDF сериализуется общим локом, потому
  что PDFium не потокобезопасен.
- Сервис не делает исходящих сетевых запросов, не запускает shell и не
  принимает пути к файлам из запроса. Путь к модели задаётся только окружением
  на сервере.
- MIME разбирается стандартной библиотекой; HTML очищается BeautifulSoup,
  скрипты и стили удаляются и не исполняются. Битые кодировки заменяются.
- Ошибки не содержат трассировок; причина недоступности модели доступна в
  `/status` и в теле 503.
- Аутентификация и CORS намеренно отсутствуют. Сервис рассчитан на запуск за
  доверенным ingress/reverse proxy; ограничения на суммарный размер HTTP-тела
  и TLS также задаются на уровне прокси.
- Счётчики ведутся в памяти процесса. При нескольких worker'ах каждый процесс
  имеет свои значения; для агрегированного мониторинга используйте счётчики
  reverse proxy или внешнюю систему метрик.

## Интеграция и слияние

- Ветка: `ml-backend`. Основные изменения находятся в `backend/`; для PDF-режима
  дополнительно обновлены `Dockerfile` (установка Tesseract), `backend/requirements.txt`
  и README с описанием эндпоинта. Контракт пакета `backend/extractors` описан в
  [ТЗ `backend/extractors/README.md`](extractors/README.md).
- Публичные интерфейсы `features.py`, `email_parser.py`, `pdf_parser.py`,
  `model_store.py` заморожены и импортируются напрямую. При слиянии с другими
  срезами нельзя переименовывать `FEATURE_NAMES`, `LABEL_COLUMN`, `ModelBundle`,
  `Prediction`, поля HTTP-схем и коды ошибок.
- Точка входа ASGI - `backend.api:app`; программная - `create_app(settings,
  service)`. `service` используется в тестах и для принудительного
  деградированного режима.
- Артефакт модели и отчёты обучения - результат `backend.ml.train`; API не
  создаёт и не изменяет их во время работы.
- Слой HTTP синхронный (`def`-обработчики выполняются в threadpool FastAPI);
  загруженный `ModelBundle` неизменяем, поэтому параллельные проверки
  безопасны в рамках одного процесса.
