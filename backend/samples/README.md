# Материалы для проверки backend

Все команды выполняются из корня репозитория. Сервис должен быть запущен:

```bash
conda activate phishnet
python -m backend.main
```

## 1. Готовые письма

| Файл | Что проверяет |
| --- | --- |
| `safe_email.eml` | Обычное текстовое письмо без ссылок и тревожных формулировок. |
| `phishing_email.eml` | HTML-письмо с требованием срочно подтвердить пароль и ссылкой на подозрительный домен. |
| `phishing_multipart.eml` | MIME `multipart/alternative`: текстовая и HTML-части, ссылка и финансовый повод. |

API принимает письмо как строку в JSON-поле `email_text`; multipart-загрузки
файла нет. Клиент читает `.eml` и передаёт его содержимое. Разбор MIME/HTML
выполняется сразу в `backend/email_parser.py`, это не заготовка на будущее.

Самый короткий способ:

```bash
python backend/samples/send_email.py backend/samples/phishing_email.eml
```

Скрипт читает файл, отправляет его в `/check` и печатает JSON-ответ. Проверка
всех трёх писем:

```bash
python - <<'PY'
import httpx

for name in ("safe_email.eml", "phishing_email.eml", "phishing_multipart.eml"):
    raw = open(f"backend/samples/{name}", encoding="utf-8").read()
    response = httpx.post(
        "http://127.0.0.1:8000/check",
        json={"email_text": raw},
        timeout=30,
    )
    body = response.json()
    print(name, response.status_code, body.get("verdict"), round(body.get("score", 0), 4), body.get("warnings"))
PY
```

Ожидаемо: `safe_email.eml` — `safe` с низким score, два фишинговых письма — `phishing` с высоким score. Точные значения зависят от версии модели.

## 2. Готовые признаки из датасета

`data/processed/emails_features.csv` содержит 17 512 строк с 35 признаками и меткой `Email Type`. Для `/check` можно взять любую строку:

```bash
python - <<'PY'
import httpx
import pandas as pd
from backend.features import FEATURE_NAMES

df = pd.read_csv("data/processed/emails_features.csv")
for label in ("Safe Email", "Phishing Email"):
    row = df[df["Email Type"] == label].iloc[0]
    features = {name: float(row[name]) for name in FEATURE_NAMES}
    response = httpx.post(
        "http://127.0.0.1:8000/check",
        json={"features": features, "top_k": 5},
        timeout=30,
    )
    body = response.json()
    print(label, response.status_code, body["verdict"], round(body["score"], 4))
    print("  признаки:", [(item["name"], round(item["contribution"], 4)) for item in body["explanations"]])
PY
```

## 3. Отложенная тестовая выборка через `/batch`

Скрипт `evaluate_dataset.py` отправляет признаки тестовой выборки пакетами по 500, сравнивает ответы API с истинными метками и считает Accuracy, Precision, Recall, F1, ROC-AUC, PR-AUC и матрицу ошибок. Используется то же разбиение 70/15/15 и тот же `seed=42`, что и при обучении, поэтому в выборку не попадают письма из train/val.

```bash
# Быстрая проверка на 500 тестовых письмах
python backend/samples/evaluate_dataset.py --limit 500

# Вся отложенная тестовая выборка: 2558 писем, 6 запросов /batch
python backend/samples/evaluate_dataset.py --limit 0 --batch-size 500
```

Метрики должны быть близки к значениям из `models/metrics.md`. Небольшое расхождение возможно из-за случайной подвыборки при `--limit 500`.

Полезные параметры:

```text
--base-url http://127.0.0.1:8000   адрес сервиса
--features data/processed/...csv   другой CSV с тем же контрактом
--limit N                           размер выборки; 0 — весь датасет
--batch-size N                     размер пакета, не больше 500
--seed N                           зерно случайной выборки
```

## 4. Swagger

Интерактивная проверка без скриптов: `http://127.0.0.1:8000/docs`.

Там можно вручную вызвать `/check` с `email_text` или `features`, `/batch`, `/health` и `/status`.

## 5. Тесты

```bash
conda activate phishnet
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest backend/tests -q
```

Тесты используют реальный артефакт `models/phishing_model.joblib` и реальные строки датасета, а не заглушки.

## 6. PDF-файлы (OCR)

`send_pdf.py` отправляет один или несколько PDF в `/check/pdf`:

```bash
python backend/samples/send_pdf.py scan1.pdf scan2.pdf
python backend/samples/send_pdf.py scan.pdf --force-ocr --top-k 3
```

Текстовый слой PDF используется, если он есть; сканированные страницы
рендерятся в изображение и распознаются Tesseract. Для локального запуска нужен
установленный `tesseract` с языковыми пакетами (`eng`, при необходимости `rus`),
в Docker-образе он уже есть. Ответ по каждому файлу содержит `pages`,
`text_pages`, `ocr_pages`, `text_chars` и результат классификации.

## 7. Проверка DOCX, изображений и CSV

Тестовые файлы находятся в каталоге `data/formats/`.

| Файл | Назначение |
| --- | --- |
| `sample.docx` | Текст, таблица, колонтитулы и гиперссылка. |
| `sample.png` | Изображение с текстом и QR-кодом. |
| `sample.jpg` | Изображение с текстом без QR-кода. |
| `sample_text.csv` | CSV с текстами писем в UTF-8 BOM. |
| `sample_cp1251.csv` | CSV с русским текстом в CP1251. |
| `sample_features.csv` | CSV с 35 признаками и дополнительной колонкой Email Type. |

Проверка DOCX:

```bash
curl -X POST http://127.0.0.1:8000/check/files -F "files=@data/formats/sample.docx"
```

Проверка изображений:

```bash
curl -X POST http://127.0.0.1:8000/check/files -F "files=@data/formats/sample.png" -F "files=@data/formats/sample.jpg"
```

Проверка CSV в режиме текста:

```bash
curl -X POST http://127.0.0.1:8000/check/csv -F "file=@data/formats/sample_text.csv" -F "mode=text"
```

Проверка CSV в режиме готовых признаков:

```bash
curl -X POST http://127.0.0.1:8000/check/csv -F "file=@data/formats/sample_features.csv" -F "mode=features"
```

Для распознавания текста изображений необходим Tesseract.
В Windows PowerShell вместо `curl` следует использовать `curl.exe`.

## Внешние данные

Если нужны дополнительные письма:

- SpamAssassin Public Corpus — ham/spam в формате `.eml`;
- Enron Email Dataset — легитимные корпоративные письма;
- Nazario Phishing Corpus — фишинговые письма;
- Kaggle Phishing Email Dataset — размеченные письма;
- PhishTank/OpenPhish — фишинговые URL, если понадобится проверка ссылок.

Сырые датасеты не коммитить в репозиторий: они большие и могут иметь ограничения лицензии. Для backend достаточно положить несколько `.eml` локально и отправить их в `/check` или `/batch`.
