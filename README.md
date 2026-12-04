# PhishNet — система обнаружения фишинговых писем

PhishNet — учебный проект по автоматическому обнаружению фишинговых писем.
Текущая реализация закрывает полный путь от датасета до работающего REST API:
разбор MIME/HTML, извлечение 35 признаков, обучение и сравнение пяти
ML-моделей, выбор и сохранение артефакта, FastAPI-сервис с объяснением
прогноза и скрипты для ручной проверки через командную строку.

Проект задуман как агентная система: отдельные компоненты анализируют
заголовки, текст, ссылки и вложения, а классификатор выносит итоговый вердикт.
Сейчас реализовано ядро — статический анализ текста письма и ML-классификатор;
агенты для заголовков, URL и вложений, а также репутационные сервисы описаны в
плане и пока не реализованы. Сервис упаковывается в Docker-образ, а GitHub
Actions проверяет код линтером и сканером уязвимостей.

| Параметр | Значение |
| --- | --- |
| Выбранная модель | XGBoost |
| Порог решения | 0.4609 |
| F1 на отложенном тесте | 0.8356 |
| PR-AUC на отложенном тесте | 0.9177 |
| Размер артефакта | 338 КБ |
| API | FastAPI, `/check`, `/batch`, `/health`, `/status` |
| Контейнер | Docker, `python:3.11-slim`, запуск от non-root |
| CI | GitHub Actions: `ruff`, `bandit` |
| Тесты | 47 pytest-тестов |

## Содержание

- [Что реализовано](#что-реализовано)
- [Архитектура](#архитектура)
- [Данные и признаки](#данные-и-признаки)
- [Модели и результаты](#модели-и-результаты)
- [Быстрый старт](#быстрый-старт)
- [Примеры CLI](#примеры-cli)
- [API](#api)
- [Обучение](#обучение)
- [Тесты](#тесты)
- [Структура репозитория](#структура-репозитория)
- [Ограничения и безопасность](#ограничения-и-безопасность)
- [План развития](#план-развития)
- [Документация](#документация)

## Что реализовано

| Компонент | Статус | Где |
| --- | --- | --- |
| Датасет и разведочный анализ | готово | `data/processed/`, `src/` |
| Извлечение 35 признаков из текста | готово | `src/extract_features.py`, `backend/features.py` |
| Разбор MIME и очистка HTML | готово | `backend/email_parser.py` |
| Обучение и сравнение 5 моделей | готово | `backend/ml/` |
| Артефакт модели и отчёт | готово | `models/` |
| FastAPI-сервис и Swagger | готово | `backend/api.py` |
| Объяснение прогноза | готово | `backend/model_store.py` |
| Тесты | готово | `backend/tests/` |
| Скрипты ручной проверки | готово | `backend/samples/` |
| Отдельный CLI-пакет `phishnet` | не реализован | — |
| Docker-образ сервиса | готово | `Dockerfile` |
| CI-проверки безопасности | готово | `.github/workflows/security.yml` |
| Sandbox-изоляция анализа, `docker-compose` | не реализованы | проектное решение в `reports/Security.docx` |
| Агенты заголовков, ссылок и вложений | не реализован | план в `reports/Plan.docx` |
| Репутационные сервисы и динамический анализ | не реализован | план |

Отдельного исполняемого файла `phishnet` пока нет. Его функции сейчас
выполняют `python -m backend.main`, `curl`, скрипты в `backend/samples/` и
`python -m backend.ml.train`; примеры приведены ниже.

## Архитектура

### Целевая архитектура

По плану проекта система состоит из нескольких специализированных компонентов
(агентов), которые можно развивать независимо:

```text
Клиент (CLI / веб-интерфейс / интеграция)
  │  HTTP JSON
  ▼
FastAPI: приём письма, валидация, вердикт
  │
  ▼
Оркестратор анализа
  ├── агент заголовков письма
  ├── агент текста и ключевых слов
  ├── агент ссылок и доменов
  ├── агент вложений
  ├── внешние репутационные сервисы (опционально)
  └── динамический анализ в Docker-sandbox (опционально)
  │
  ▼
ML-классификатор → вердикт, вероятность, объяснение
```

Такое разделение позволяет добавлять новые признаки и источники данных, не
перестраивая API. Контейнеризация нужна для изоляции анализа потенциально
враждебного HTML и вложений: входные данные в проекте заведомо недоверенные.

### Реализованный контур

В текущей реализации покрыта нижняя половина схемы — от признаков до
HTTP-слоя:

```text
data/processed/emails_features.csv
  │
  ▼
backend/ml/dataset.py — проверка контракта, дедупликация, split 70/15/15
  │
  ▼
backend/ml/train.py — обучение 5 кандидатов, выбор по PR-AUC, подбор порога
  │
  ▼
models/phishing_model.joblib + metrics.json + metrics.md
  │
  ▼
backend/model_store.py — загрузка пакета, predict_proba, окклюзионное объяснение
  │
  ▼
backend/service.py — лимиты, счётчики, разбор письма, деградированный режим
  │
  ▼
backend/api.py — FastAPI: /check, /batch, /health, /status
```

| Модуль | Назначение |
| --- | --- |
| `backend/config.py` | Настройки из переменных окружения `PHISHNET_*`. |
| `backend/errors.py` | Доменные исключения с HTTP-статусом и кодом. |
| `backend/schemas.py` | Pydantic-схемы запросов и ответов, OpenAPI. |
| `backend/features.py` | Контракт 35 признаков, валидация, извлечение из текста. |
| `backend/email_parser.py` | Разбор MIME/HTML в обычный текст без исполнения скриптов. |
| `backend/model_store.py` | Загрузка и проверка артефакта, прогноз, объяснение. |
| `backend/service.py` | Состояние модели, лимиты, счётчики, бизнес-логика. |
| `backend/api.py` | Маршруты, обработчики ошибок, Swagger/OpenAPI. |
| `backend/main.py` | Запуск uvicorn через `python -m backend.main`. |
| `backend/ml/dataset.py` | Загрузка CSV, проверка, дедупликация, стратифицированный split. |
| `backend/ml/models.py` | Фабрика пяти моделей-кандидатов. |
| `backend/ml/metrics.py` | Метрики и подбор порога по F1. |
| `backend/ml/train.py` | Обучение, выбор модели, сохранение артефактов. |
| `src/extract_features.py` | Офлайн-экстрактор признаков из текста письма. |
| `backend/samples/` | `.eml`-примеры и скрипты ручной проверки. |

### Как проходит проверка письма

1. Клиент отправляет JSON в `POST /check`: либо `features` с 35 признаками,
   либо `email_text` с содержимым `.eml`/HTML.
2. Pydantic проверяет, что передан ровно один источник данных, а `top_k`
   находится в диапазоне `1..20`.
3. Для `features` выполняется проверка состава, порядка, конечности,
   неотрицательности и диапазонов `*_ratio`.
4. Для `email_text` MIME декодируется стандартной библиотекой, HTML очищается
   BeautifulSoup, скрипты и стили удаляются. Затем `features_from_text`
   вызывает `src.extract_features.extract_features` и проверяет контракт.
5. `ModelBundle.check` строит DataFrame с точным порядком колонок, получает
   вероятность фишинга и сравнивает её с порогом модели.
6. Если запрошено объяснение, каждый признак по очереди заменяется на
   тренировочную медиану; разность вероятностей показывает вклад признака.
7. API возвращает вердикт, `score`, порог, `confidence`, версию модели,
   объяснения и предупреждения.

Пакетный режим `POST /batch` выполняет те же шаги для списка писем, прерывается
на первой ошибке и указывает индекс проблемного элемента `items[N]`.

## Данные и признаки

Исходный датасет — `data/processed/emails_features.csv`: 17 512 строк, колонка
метки `Email Type` и 35 числовых признаков. Метка `Phishing Email` считается
положительным классом, `Safe Email` — отрицательным.

| Параметр | Значение |
| --- | --- |
| Строк в исходном CSV | 17 512 |
| Удалено точных дублей признаков | 461 |
| Строк после дедупликации | 17 051 |
| Safe / Phishing | 10 709 / 6 342 |
| Разбиение train / val / test | 11 935 / 2 558 / 2 558 |
| Seed | 42 |

Признаки считаются по нормализованному тексту письма: для MIME-сообщений
берётся текстовая часть (или HTML после очистки) и тема `Subject`. Вложения и
остальные заголовки в текущей версии не анализируются.

| Группа | Кол-во | Признаки |
| --- | ---: | --- |
| Объём и структура | 6 | `char_count`, `word_count`, `line_count`, `empty_line_count`, `avg_word_length`, `unique_word_ratio` |
| Символы и пунктуация | 8 | `digit_count`, `digit_ratio`, `uppercase_count`, `uppercase_ratio`, `exclamation_count`, `exclamation_per_100_words`, `question_count`, `question_per_100_words` |
| Ссылки и адреса | 7 | `url_count`, `url_char_count`, `avg_url_length`, `url_per_100_words`, `url_char_ratio`, `email_address_count`, `email_per_100_words` |
| Ключевые слова | 14 | `total_keyword_*`, `urgency_*`, `verification_*`, `credentials_*`, `financial_*`, `threat_*`, `reward_*` (count и per 100 words) |

Полный контракт: ровно 35 ключей в порядке `FEATURE_NAMES`; все значения
конечные и неотрицательные, признаки-отношения `*_ratio` лежат в `[0, 1]`.
Источник истины — `backend/features.py`; полный список с описанием — в
[`backend/README.md`](backend/README.md#контракт-признаков).

Разведочный анализ (`data/processed/feature_analysis.csv`) показывает, что
классы различаются прежде всего по восклицательным знакам, общей частоте
ключевых слов, лексическому разнообразию и доле заглавных букв. При этом часть
признаков ведёт себя неинтуитивно: в этом датасете у safe-писем в среднем
больше URL и email-адресов. Поэтому модель нельзя читать как набор простых
правил — она учитывает совокупность признаков.

## Модели и результаты

Сравнивались пять кандидатов. Модели обучались на train, сравнивались на
validation по PR-AUC (при равенстве — по F1 при 0.5), после чего победитель
переобучался на train+val, а порог подбирался по максимуму F1 на validation.
Тестовая выборка использовалась один раз.

Сравнение кандидатов на валидационной выборке:

| Модель | ROC-AUC | PR-AUC | F1 при 0.5 | F1 при tuned | Порог |
| --- | ---: | ---: | ---: | ---: | ---: |
| `logistic_regression` | 0.8483 | 0.7884 | 0.6978 | 0.7416 | 0.3872 |
| `random_forest` | 0.9191 | 0.8873 | 0.7993 | 0.8076 | 0.4279 |
| `hist_gradient_boosting` | 0.9288 | 0.8950 | 0.8122 | 0.8146 | 0.5437 |
| `linear_svc_calibrated` | 0.8445 | 0.7857 | 0.6850 | 0.7364 | 0.3859 |
| **`xgboost`** | 0.9251 | **0.8965** | 0.8081 | 0.8133 | 0.4609 |

XGBoost выбран по максимальному PR-AUC. Разрыв с `hist_gradient_boosting`
минимален (0.8965 против 0.8950), и HGB даже немного лучше по F1 на
валидации, поэтому он остаётся близкой альтернативой, если не хочется добавлять
зависимость от `xgboost`.

Итоговые метрики выбранной модели на отложенном тесте:

| Метрика | Порог 0.5 | Настроенный порог 0.4609 |
| --- | ---: | ---: |
| Accuracy | 0.8800 | 0.8788 |
| Precision | 0.8570 | 0.8428 |
| Recall | 0.8128 | 0.8286 |
| F1 | 0.8343 | **0.8356** |
| ROC-AUC | 0.9403 | 0.9403 |
| PR-AUC | 0.9177 | 0.9177 |
| TN / FP / FN / TP | 1478 / 129 / 178 / 773 | 1460 / 147 / 163 / 788 |

Подбор порога повышает recall (находит больше фишинга) ценой небольшого
снижения precision. При выборе порога для реальной эксплуатации стоит
отталкиваться от допустимой доли ложных срабатываний, а не только от F1.

Краткое описание принципа работы каждой модели, её гиперпараметров и причин
выбора — в [`models/models.md`](models/models.md). Полный отчёт обучения —
в [`models/metrics.md`](models/metrics.md).

## Быстрый старт

Требуется Python 3.10 или новее, либо Docker (см.
[«Запуск в Docker»](#запуск-в-docker)). Проверенный вариант — Python 3.10.22;
версии зависимостей зафиксированы в `backend/requirements.txt`. Все команды
выполняются из корня репозитория.

### Вариант 1: venv

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -r backend/requirements-dev.txt
```

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r backend/requirements-dev.txt
```

Если PowerShell блокирует активацию, разрешите её только для текущего окна:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### Вариант 2: conda

```bash
conda env create -f backend/environment.yml
conda activate phishnet
python -m pip install -U pip
python -m pip install -r backend/requirements-dev.txt
```

Если окружение уже создано, достаточно `conda activate phishnet`. Для
обновления:

```bash
conda env update -n phishnet -f backend/environment.yml
python -m pip install -r backend/requirements-dev.txt
```

### Запуск сервиса

Артефакт `models/phishing_model.joblib` уже лежит в репозитории, поэтому
обучать модель перед первым запуском не нужно:

```bash
python -m backend.main
```

Сервис поднимется на `http://127.0.0.1:8000`. Альтернативный запуск:

```bash
uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Проверка готовности:

```bash
curl -sS http://127.0.0.1:8000/health
```

Ожидаемый ответ при загруженной модели:

```json
{"status": "ok", "ready": true, "model_loaded": true}
```

В Windows PowerShell команда `curl` может быть алиасом `Invoke-WebRequest`;
используйте `curl.exe`, чтобы примеры ниже работали без изменений.

Swagger UI — `http://127.0.0.1:8000/docs`, ReDoc —
`http://127.0.0.1:8000/redoc`, OpenAPI-схема — `/openapi.json`.

Если артефакт отсутствует или несовместим, сервис запускается в
деградированном режиме: `/health` и `/status` отвечают 200, а `/check` и
`/batch` — 503 с причиной.

### Запуск в Docker

В репозитории есть `Dockerfile` для сервиса: базовый образ `python:3.11-slim`,
зависимости из `backend/requirements.txt`, запуск от непривилегированного
пользователя `appuser`.

```bash
docker build -t phishnet .
docker run --rm -p 127.0.0.1:8000:8000 -e PHISHNET_HOST=0.0.0.0 phishnet
```

Внутри контейнера uvicorn по умолчанию слушает `127.0.0.1`, поэтому переменная
`PHISHNET_HOST=0.0.0.0` обязательна для доступа с хоста. Остальные переменные
`PHISHNET_*` передаются так же, например:

```bash
docker run --rm -p 127.0.0.1:8000:8000 -e PHISHNET_HOST=0.0.0.0 \
  -e PHISHNET_LOG_LEVEL=DEBUG phishnet
```

Образ собирается из всего каталога (`COPY . .`) и уже содержит датасет и
артефакт модели, поэтому обучение перед сборкой не требуется. Проверка
готовности та же:

```bash
curl -sS http://127.0.0.1:8000/health
```

### Переменные окружения

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `PHISHNET_MODEL_PATH` | `<корень>/models/phishing_model.joblib` | Путь к артефакту модели. |
| `PHISHNET_MAX_EMAIL_CHARS` | `200000` | Максимум символов в `email_text`. |
| `PHISHNET_MAX_BATCH_SIZE` | `500` | Максимум элементов в `items`. |
| `PHISHNET_TOP_K` | `5` | Число объяснений по умолчанию. |
| `PHISHNET_LOG_LEVEL` | `INFO` | Уровень логирования. |
| `PHISHNET_HOST` | `127.0.0.1` | Хост для `python -m backend.main`. |
| `PHISHNET_PORT` | `8000` | Порт для `python -m backend.main`. |

## Примеры CLI

Отдельной команды `phishnet` пока нет. Ниже — команды, которые закрывают те же
сценарии: проверку одного письма, пакетную проверку, обучение и диагностику.

| Сценарий | Команда |
| --- | --- |
| Запустить сервис | `python -m backend.main` |
| Проверить здоровье | `curl -sS http://127.0.0.1:8000/health` |
| Статус и метаданные модели | `curl -sS http://127.0.0.1:8000/status` |
| Проверить `.eml` | `python backend/samples/send_email.py backend/samples/phishing_email.eml` |
| Проверить весь тестовый набор | `python backend/samples/evaluate_dataset.py --limit 0 --batch-size 500` |
| Обучить модель заново | `python -m backend.ml.train --features data/processed/emails_features.csv --output models --seed 42` |
| Запустить тесты | `python -m pytest backend/tests -q` |

### Проверка одного письма

```bash
python backend/samples/send_email.py backend/samples/phishing_email.eml
```

Скрипт читает `.eml`, отправляет его в `/check` и печатает JSON-ответ. Без
объяснений:

```bash
python backend/samples/send_email.py backend/samples/phishing_email.eml --no-explanation
```

Ожидаемый результат на текущем артефакте:

| Файл | Вердикт | `score` |
| --- | --- | ---: |
| `safe_email.eml` | `safe` | ≈ 0.31 |
| `phishing_email.eml` | `phishing` | ≈ 0.98 |
| `phishing_multipart.eml` | `phishing` | ≈ 0.95 |

Точные значения зависят от версии модели; важно, что safe-письмо остаётся
ниже порога, а два фишинговых — выше.

Проверка всех трёх примеров (bash):

```bash
for f in backend/samples/*.eml; do
  python backend/samples/send_email.py "$f"
done
```

То же в PowerShell:

```powershell
Get-ChildItem backend/samples/*.eml | ForEach-Object {
  python backend/samples/send_email.py $_.FullName
}
```

### Проверка сырого текста через curl

```bash
curl -sS http://127.0.0.1:8000/check \
  -H 'Content-Type: application/json' \
  -d '{
    "email_text": "From: security@example.com\nSubject: Account verification\n\nURGENT: verify your password at http://example.com/login immediately.",
    "include_explanation": true,
    "top_k": 5
  }'
```

`email_text` — строка; файл `.eml` можно передать целиком. Multipart-загрузки
файла в API нет.

### Пакетная проверка через curl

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

### Проверка на отложенной тестовой выборке

`evaluate_dataset.py` берёт те же train/val/test, что и обучение (`seed=42`),
отправляет признаки тестовой части в `/batch` и считает метрики. Быстрая
проверка на 500 письмах:

```bash
python backend/samples/evaluate_dataset.py --limit 500
```

Вся тестовая выборка (2 558 писем, 6 пакетов по 500):

```bash
python backend/samples/evaluate_dataset.py --limit 0 --batch-size 500
```

Метрики должны быть близки к `models/metrics.md`; небольшое расхождение
возможно из-за случайной подвыборки при `--limit 500`.

Полезные параметры:

```text
--base-url http://127.0.0.1:8000   адрес сервиса
--features data/processed/...csv   другой CSV с тем же контрактом
--limit N                           размер выборки; 0 — весь датасет
--batch-size N                      размер пакета, не больше 500
--seed N                            зерно случайной выборки
```

### Обучение из CLI

```bash
python -m backend.ml.train \
  --features data/processed/emails_features.csv \
  --output models \
  --seed 42
```

Скрипт печатает таблицу сравнения кандидатов, выбирает модель по PR-AUC на
валидации и сохраняет `models/phishing_model.joblib`, `models/metrics.json` и
`models/metrics.md`.

### Тесты из CLI

```bash
python -m pytest backend/tests -q
```

Если сторонние pytest-плагины ломают автозагрузку, отключите её:

```bash
# bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest backend/tests -q
```

```powershell
# PowerShell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
python -m pytest backend/tests -q
```

## API

Базовый адрес в примерах — `http://127.0.0.1:8000`.

| Метод | Путь | Назначение |
| --- | --- | --- |
| `GET` | `/health` | Liveness: 200, если процесс жив; готовность — в `ready`. |
| `GET` | `/status` | Готовность, метаданные модели, лимиты, счётчики, причина деградации. |
| `POST` | `/check` | Проверка одного письма. |
| `POST` | `/batch` | Проверка пакета писем. |

`POST /check` принимает ровно одно из полей:

- `features` — объект с 35 числовыми признаками;
- `email_text` — сырой текст письма, включая MIME-заголовки.

Необязательные поля: `include_explanation` (по умолчанию `true`) и `top_k`
(1..20, по умолчанию из `PHISHNET_TOP_K`).

Ответ `/check`:

| Поле | Тип | Описание |
| --- | --- | --- |
| `verdict` | `"phishing"` \| `"safe"` | Итоговый вердикт. |
| `is_phishing` | boolean | Флаг фишинга. |
| `score` | number | Вероятность фишинга в `[0, 1]`. |
| `threshold` | number | Порог модели. |
| `confidence` | number | `score` для фишинга, иначе `1 - score`. |
| `model_version` | string | Версия артефакта. |
| `explanations` | array | До `top_k` вкладов, отсортированных по модулю вклада. |
| `warnings` | array | Предупреждения, например об очистке HTML или пустом теле. |

Элемент `explanations`: `name`, `value`, `baseline`, `contribution`,
`direction` (`increases_phishing_risk` или `decreases_phishing_risk`).
`contribution` — разность вероятности фишинга и вероятности после замены
признака на тренировочную медиану.

Ответ `/batch`: `results` (в порядке `items`), `total`, `phishing_count`,
`safe_count`, `elapsed_ms`.

Основные ошибки:

| Статус | `code` | Причина |
| --- | --- | --- |
| 413 | `email_too_large` | Длина `email_text` больше лимита. |
| 422 | `validation_error` | Нарушена схема запроса. |
| 422 | `invalid_features` | Набор признаков не соответствует контракту. |
| 422 | `invalid_request` | Например, размер пакета больше лимита. |
| 503 | `model_unavailable` | Модель не загружена или несовместима. |
| 503 | `feature_extraction_unavailable` | Модуль `src.extract_features` недоступен. |

Доменные ошибки возвращаются как `{"detail": "...", "code": "..."}`;
трассировки стека клиенту не отдаются. Полное описание API —
в [`backend/README.md`](backend/README.md#api).

## Обучение

Обучение — отдельный офлайн-скрипт, внутри API оно не запускается:

```bash
python -m backend.ml.train \
  --features data/processed/emails_features.csv \
  --output models \
  --seed 42
```

Порядок:

1. CSV проверяется на состав и порядок колонок, числовые значения,
   неотрицательность и диапазоны `*_ratio`.
2. Удаляются точные дубли признаков (461 строка).
3. Выполняется стратифицированное разбиение 70/15/15 с `seed=42`.
4. Обучаются пять кандидатов: логистическая регрессия, случайный лес,
   HistGradientBoosting, калиброванный LinearSVC и XGBoost.
5. Победитель выбирается по PR-AUC на валидации; порог подбирается по F1.
6. Модель переобучается на train+val, оценивается на test и сохраняется вместе
   с метаданными, порогом и медианами признаков.

Артефакт при загрузке проверяется на версию схемы, порядок признаков, порог,
baseline и обязательные метаданные. Поэтому старый или частично
сгенерированный файл не будет молча использован.

## Тесты

```bash
python -m pytest backend/tests -q
```

Тесты покрывают:

- контракт 35 признаков и валидацию значений;
- загрузку артефакта, порядок колонок, окклюзионное объяснение и пакетный
  инференс;
- обучение и сохранение загружаемого артефакта;
- HTTP-слой: `/check`, `/batch`, `/health`, `/status`, ошибки 413/422/503,
  деградированный режим без модели.

API-тесты используют реальный артефакт и реальные строки датасета, а не
заглушки. Сетевые вызовы не выполняются. Если артефакта
`models/phishing_model.joblib` нет, сначала выполните обучение (см. раздел
[«Обучение»](#обучение)): тесты не пропускаются, а падают с понятным
сообщением.

Отдельно от тестов в CI работает workflow `.github/workflows/security.yml`:
на push и на pull request в `main` он запускает статические проверки `ruff` и
`bandit`. `pytest` и сборка Docker-образа в CI пока не запускаются; подробности
о шагах CI — в разделе
[«Ограничения и безопасность»](#ограничения-и-безопасность).

## Структура репозитория

```text
.
├── .github/
│   └── workflows/
│       └── security.yml       # CI: ruff, bandit, pip-audit
├── Dockerfile                 # образ сервиса (python:3.11-slim, non-root)
├── backend/
│   ├── api.py                 # FastAPI-приложение и маршруты
│   ├── config.py              # настройки PHISHNET_*
│   ├── email_parser.py        # MIME/HTML → текст
│   ├── features.py            # контракт 35 признаков
│   ├── model_store.py         # загрузка модели, прогноз, объяснение
│   ├── service.py             # сервисный слой
│   ├── ml/                    # обучение и сравнение моделей
│   ├── samples/               # .eml-примеры и скрипты проверки
│   ├── tests/                 # pytest
│   └── README.md              # подробная документация backend
├── data/processed/
│   ├── emails_features.csv    # датасет признаков
│   ├── feature_analysis.csv   # сравнение распределений
│   └── plots/                 # графики разведочного анализа
├── models/
│   ├── phishing_model.joblib  # артефакт модели
│   ├── metrics.json           # полные метрики обучения
│   ├── metrics.md             # отчёт обучения
│   └── models.md              # описание моделей и принципов работы
├── src/
│   ├── extract_features.py    # извлечение признаков
│   ├── validate_features.py   # проверка датасета
│   ├── analyze_features.py    # разведочный анализ
│   └── visual_features.py     # графики
├── reports/                   # отчёты по предметной области, безопасности, плану
└── README.md
```

## Ограничения и безопасность

- Анализируется только текст письма: заголовки (кроме `Subject`), вложения и
  репутация доменов не используются. Ссылки считаются как строки, но не
  открываются и не проверяются по чёрным спискам.
- Сервис не делает исходящих сетевых запросов, не запускает shell и не
  принимает пути к файлам из запроса. Путь к модели задаётся только окружением
  на сервере.
- MIME разбирается стандартной библиотекой; HTML очищается BeautifulSoup,
  скрипты и стили удаляются и не исполняются. Битые кодировки заменяются.
- Действуют лимиты: `PHISHNET_MAX_EMAIL_CHARS` (200 000 символов),
  `PHISHNET_MAX_BATCH_SIZE` (500), `top_k` в диапазоне 1..20.
- Аутентификация и CORS намеренно отсутствуют. Сервис рассчитан на запуск за
  доверенным reverse proxy; ограничения на размер HTTP-тела и TLS задаются на
  уровне прокси.
- Счётчики хранятся в памяти процесса. При нескольких worker'ах у каждого
  процесса свои значения.
- Качество измерено на отложенной части того же датасета, а не на реальном
  почтовом трафике. Перед внедрением нужна проверка на свежих письмах и
  мониторинг дрейфа.
- Docker-образ собирается, но sandbox-изоляции анализа нет: динамический
  анализ HTML/JS не выполняется, `docker-compose` и Dockerfile для CLI
  отсутствуют. `.dockerignore` тоже нет, поэтому `COPY . .` кладёт в образ весь
  каталог, включая датасет и отчёты.
- CI выполняет только статические проверки: `ruff` запускается с
  `--exit-zero`, шаги установки зависимостей и `pip-audit` пропускаются
  (workflow ищет `requirements.txt` в корне, а он лежит в `backend/`),
  `pytest` и сборка образа не запускаются.

## План развития

- CLI-приложение `phishnet` с командами `check`, `batch`, `train`, `status`,
  выводом в human-readable и JSON (Typer/Click + Rich).
- `docker-compose.yml` и Dockerfile для CLI: сейчас есть только Dockerfile
  сервиса.
- Агенты для заголовков, URL/доменов и вложений; проверка ссылок без перехода
  по ним.
- Репутационные сервисы и threat intelligence (PhishTank/OpenPhish и др.).
- Динамический анализ в изолированном sandbox для HTML/JS.
- CI: запуск тестов, проверка качества модели и сборка образа в дополнение к
  текущим `ruff` и `bandit`.
- Веб-интерфейс для ручной проверки писем.
- Мониторинг качества и дрейфа на реальном трафике.

## Документация

| Файл | Содержание |
| --- | --- |
| [`backend/README.md`](backend/README.md) | Подробно про backend: контракт, API, ошибки, запуск, тесты. |
| [`models/metrics.md`](models/metrics.md) | Отчёт обучения: сравнение кандидатов и метрики на тесте. |
| [`models/models.md`](models/models.md) | Краткое описание моделей и принципа их работы. |
| [`backend/samples/README.md`](backend/samples/README.md) | Ручная проверка через `.eml` и `/batch`. |
| `reports/Phishing.docx` | Предметная область: фишинг, URL/HTML-признаки, методы детектирования. |
| `reports/Security.docx` | Модель угроз и требования к изоляции анализа. |
| `reports/Plan.docx` | План реализации: Docker, GitHub, Python, FastAPI, CLI. |
