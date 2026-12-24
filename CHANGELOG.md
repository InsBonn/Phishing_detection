# CHANGELOG: PhishNet

## `f92e955` · 23:36:49 2026-12-24 (+07:00) · Реализация веб-интерфейса на Streamlit

**Автор:** tsugan-afk

Реализован веб-интерфейс на Streamlit с поддержкой ручного
ввода текста письма и загрузки нескольких файлов.

Добавлена проверка документов PDF, DOCX и изображений PNG, JPEG
через `POST /check/files`. Реализована проверка CSV-файлов
в текстовом режиме с автоматическим определением колонки.

Добавлен предпросмотр текстовых файлов и изображений,
отображение результатов проверки, предупреждений и ошибок.

Реализован выбор количества наиболее значимых признаков модели
(топ-k от 1 до 20) с возможностью скрытия пояснений.

Обновлена документация по установке и запуску веб-интерфейса.

**Файлы:** `frontend/app.py`, `frontend/requirements.txt`,
`README.md`, `CHANGELOG.md`.

---

## `d286309` · 01:37:34 2026-12-23 (+07:00) · Исправление безопасности XML-парсера DOCX

**Автор:** boogiselle

- Устранено замечание Bandit B314.
- Добавлена зависимость defusedxml==0.7.1.
- Запрещена обработка DTD и XML-сущностей.
- Добавлен тест безопасности XML-парсера.
- Обновлена документация.

---

## `5b398c8` · 01:13:24 2026-12-23 (+07:00) · Добавлена поддержка DOCX, PNG, JPEG, QR и CSV

**Автор:** boogiselle

Реализованы извлекатели содержимого DOCX, PNG, JPEG и CSV.
Добавлено распознавание QR-кодов, извлечение гиперссылок,
поддержка кодировок UTF-8 BOM и CP1251, автоматическое определение
текстовой колонки CSV и валидация 35 числовых признаков.

Добавлены проверки ограничений размера файлов, изображений,
распакованных документов и извлечённого содержимого.

Подготовлены тестовые файлы, модульные тесты извлекателей
и обновлена документация проекта.

**Файлы:** `backend/extractors/docx.py`,
`backend/extractors/image.py`, `backend/extractors/qr.py`,
`backend/extractors/csv.py`, `backend/requirements.txt`,
`backend/tests/test_extractors_*.py`, `data/formats/`,
`README.md`, `backend/README.md`, `backend/samples/README.md`.

---

## `01d003a` · 2026-12-18 08:09:02 (+07:00) · Добавила проверку PDF с OCR и обновила документацию

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 13 файлов, +1395 / -34

Добавлена загрузка PDF: эндпоинт `POST /check/pdf` принимает несколько файлов,
берёт текст из текстового слоя, а сканированные страницы рендерит в изображение
и распознаёт через OCR (Tesseract). Распознанный текст проходит те же 35
признаков и модель; в ответе есть статистика по страницам и OCR. Для Swagger UI
поле `files` в OpenAPI помечено как `format: binary`, иначе вместо выбора файлов
показывался массив строк.

Также обновлены Dockerfile (Tesseract с языками eng и rus и
`PHISHNET_HOST=0.0.0.0`), зависимости, документация backend и тесты.

**Файлы:** `Dockerfile`, `backend/README.md`, `backend/api.py`, `backend/config.py`,
`backend/errors.py`, `backend/pdf_parser.py`, `backend/requirements.txt`,
`backend/samples/README.md`, `backend/samples/send_pdf.py`, `backend/schemas.py`,
`backend/service.py`, `backend/tests/test_api.py`, `backend/tests/test_pdf.py`.

---

## `1e42198` · 2026-12-18 07:29:55 (+07:00) · Merge pull request #4 from InsBonn/security-and-front

**Автор:** InsBonn `<2007kko@mail.ru>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 3 файла, +418

Слияние ветки `security-and-front` в `main` через GitHub (второй родитель `b0220d2`, первый `a40a96d`). Собственных изменений коммит не вносит: он переносит в `main` веб-интерфейс из трёх файлов, `frontend/index.html`, `frontend/style.css` и `frontend/script.js`.

**Файлы:** `frontend/index.html` (+55), `frontend/script.js` (+163), `frontend/style.css` (+200).

---

## `a40a96d` · 2026-12-18 07:28:58 (+07:00) · Merge pull request #3 from InsBonn/data-science

**Автор:** InsBonn `<2007kko@mail.ru>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 13 файлов, +86 173 / -640

Слияние ветки `data-science` в `main` через GitHub (второй родитель `cd13bbf`, первый `b07427d`). Собственных изменений коммит не вносит: он переносит в `main` новый объединённый датасет, скрипты его подготовки и обновлённый README. README.md заменён описанием части по подготовке датасета, поэтому прежнее общее описание проекта в `main` перезаписано.

**Файлы:** `README.md` (+156 / -640), `data/processed/emails_features_merged.csv` (47 337 строк), `data/processed/emails_features_merged.pdf` (14 МБ), `data/processed/extra_emails_features.csv` (30 652 строки), `data/processed/feature_analysis_merged.csv` (36 строк), `data/processed/plots/exclamation_analysis_merged.png`, `src/check.py` (26), `src/clean_new_dataset.py` (45), `src/extract_features2.py` (157), `src/merge_features.py` (29), `src/merge_new_dataset.py` (22), `src/new_analyze_dataset.py` (46), `src/visual_merged_features.py` (68).

---

## `cd13bbf` · 2026-12-17 01:02:53 (+07:00) · new dataset

**Автор:** Kaurova Daria `<etodeya@gmail.com>` · **Объём:** 13 файлов, +86 173 / -640

Добавлен дополнительный набор писем (30 651 строка) и объединён с исходным (17 512 строк): после удаления полностью совпадающих строк признаков в `emails_features_merged.csv` осталось 47 336 записей (27 320 безопасных и 20 016 фишинговых), 35 признаков и метка `Email Type`. Итоговый датасет также экспортирован в PDF: все 47 336 записей и 36 столбцов.

Добавлены скрипты: `merge_new_dataset.py` (склейка train/test parquet), `clean_new_dataset.py` (очистка и стандартизация меток), `extract_features2.py` (извлечение 35 признаков для дополнительного набора), `merge_features.py` (объединение признаков), `new_analyze_dataset.py` и `visual_merged_features.py` (анализ и график), `check.py` (проверка качества). README.md заменён описанием этой части работы.

**Файлы:** `README.md` (+156 / -640), `data/processed/emails_features_merged.csv`, `data/processed/emails_features_merged.pdf`, `data/processed/extra_emails_features.csv`, `data/processed/feature_analysis_merged.csv`, `data/processed/plots/exclamation_analysis_merged.png`, `src/check.py`, `src/clean_new_dataset.py`, `src/extract_features2.py`, `src/merge_features.py`, `src/merge_new_dataset.py`, `src/new_analyze_dataset.py`, `src/visual_merged_features.py`.

---

## `b0220d2` · 2026-12-11 04:05:24 (+07:00) · Update script.js

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 1 файл, -20

Из `frontend/script.js` удалена проверка доступности API: функция `checkApi()` запрашивала `/status` и выводила готовность модели, а также её вызов. Вместе с удалённым ранее элементом `apiStatus` это убирает индикатор состояния API из интерфейса.

**Файлы:** `frontend/script.js` (-20).

---

## `2fba2be` · 2026-12-11 04:02:59 (+07:00) · Update index.html

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 1 файл, -1

Из `frontend/index.html` удалён элемент `apiStatus` со строкой «Проверка API...»: индикатор состояния API больше не выводится в шапке страницы.

**Файлы:** `frontend/index.html` (-1).

---

## `11ac041` · 2026-12-11 03:58:35 (+07:00) · Create script.js

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 1 файл, +183

Создан `frontend/script.js`: логика веб-интерфейса. Переключение вкладок «Текст письма» и «Загрузить файл», чтение `.eml`/`.txt`/`.html`, проверка расширения и размера (до 2 МБ), отправка текста в `POST /check` и вывод вердикта, оценки риска, объяснений и предупреждений. В этой версии также была проверка доступности API через `/status`.

**Файлы:** `frontend/script.js` (+183).

---

## `f675cfb` · 2026-12-11 03:57:19 (+07:00) · Create style.css

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 1 файл, +200

Создан `frontend/style.css`: оформление страницы PhishNet в тёмной теме, карточки, вкладки, поле ввода, зона загрузки файла, кнопка проверки и блоки результата.

**Файлы:** `frontend/style.css` (+200).

---

## `881d691` · 2026-12-11 03:56:00 (+07:00) · Create index.html

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub `<noreply@github.com>` · **Объём:** 1 файл, +56

Создан `frontend/index.html`: страница PhishNet с вкладками «Текст письма» и «Загрузить файл», полем для текста, загрузкой `.eml`/`.txt`/`.html`, кнопкой проверки и секциями результата, объяснений и предупреждений. В шапке изначально был элемент состояния API `apiStatus`.

**Файлы:** `frontend/index.html` (+56).

---

## `c222318` · 2026-12-04 07:37:47 (+07:00) · Добавлен Журнал Изменений и обновлен основной README

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 2 файла, +220 / -9

Создан `CHANGELOG.md`: журнал изменений по коммитам, по одной записи на коммит.
В нём задокументированы все предыдущие коммиты `main` (отчёты, датасет, backend
и модель, Docker, CI, слияние PR #2) с автором, датой, объёмом, описанием работы
и списком файлов.

README актуализирован под коммиты `f926454` (`Dockerfile`) и `0618939`
(CI-workflow): Docker-образ и CI-проверки добавлены в таблицы состояния,
появился раздел «Запуск в Docker» с командой сборки и оговоркой про
`PHISHNET_HOST=0.0.0.0`, обновлены структура репозитория, ограничения
(sandbox-изоляция, нюансы CI) и план развития.

**Файлы:** `CHANGELOG.md` (+159), `README.md` (+61 / -9).

---

## `96b266a` · 2026-12-03 11:52:54 (+07:00) · Merge pull request #2 from InsBonn/security

**Автор:** InsBonn `<2007kko@mail.ru>` · **Коммитер:** GitHub `<noreply@github.com>` ·
**Объём:** 45 файлов, +23 336 / -1

Слияние ветки `security` в `main` через веб-интерфейс GitHub (второй родитель `0618939`,
первый `410b429`). Собственных изменений коммит не вносит: он объединяет истории и делает
доступным в `main` весь код из `ml-backend` вместе с `Dockerfile` и CI-пайплайном. Именно после
этого коммита `main` перестал быть набором отчётов и стал полным состоянием проекта.

**Файлы:** весь проект (diff против прежнего `main`): `backend/` (30 файлов), `models/` (4),
`data/processed/` (3), `src/` (4), `reports/` (3), `Dockerfile`, `.github/workflows/security.yml`,
`README.md`, `.gitignore`.

---

## `0618939` · 2026-12-03 11:40:18 (+07:00) · Create security.yml

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub · **Объём:** 1 файл, +34

Добавлен workflow GitHub Actions «Security Checks»: запускается на push в любую ветку и на
pull request в `main`. Ставит Python 3.11 и инструменты `ruff`, `bandit`, `pip-audit`, затем
выполняет линтинг (`ruff check . --exit-zero`), сканирование кода на типовые уязвимости
(`bandit -r . -ll`) и аудит зависимостей (`pip-audit -r requirements.txt`).

**Файлы:** `.github/workflows/security.yml` (34 строки).

---

## `f926454` · 2026-12-03 11:38:16 (+07:00) · Create Dockerfile

**Автор:** Tsugan `<tsugannelox@gmail.com>` · **Коммитер:** GitHub · **Объём:** 1 файл, +16

Первый Docker-образ сервиса: базовый `python:3.11-slim`, установка `backend/requirements.txt`,
копирование проекта, создание непривилегированного пользователя `appuser` и запуск сервиса от
его имени (`CMD ["python", "-m", "backend.main"]`). Закрывает требование плана о запуске в
изолированном контейнере.

**Файлы:** `Dockerfile` (16 строк).

---

## `20bdd38` · 2026-11-27 05:32:09 (+07:00) · Добавила отчёт по всем протестированным моделям

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 1 файл, +205

Отчёт `models/models.md`: разбор пяти сравнивавшихся моделей (Logistic Regression, Random
Forest, HistGradientBoosting, калиброванный LinearSVC, XGBoost), их принцип работы,
конфигурация, результат на валидации, плюсы и минусы. Отдельно объяснено, почему выбран
XGBoost, почему не нейросети, какие у подхода ограничения и как воспроизвести обучение.

**Файлы:** `models/models.md` (205 строк).

---

## `107a986` · 2026-11-27 05:31:33 (+07:00) · Обновила README.md по ТЗ проекта

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 1 файл, +663 / -1

Однострочный README заменён полноценным описанием по требованиям проекта: целевая и
реализованная архитектура, данные и 35 признаков, таблица сравнения моделей и метрики на тесте,
быстрый старт (venv и conda), примеры CLI/curl, описание API и кодов ошибок, обучение, тесты,
структура репозитория, ограничения и безопасность, план развития, ссылки на документацию.

**Файлы:** `README.md` (+663 / -1).

---

## `05fb1ae` · 2026-11-27 04:43:01 (+07:00) · Добавила models со статистикой моделей обнаружения фишинга

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 3 файла, +273 и бинарный артефакт 345 633 байта

Закоммичен результат обучения: пакет модели `phishing_model.joblib` (XGBoost, порог 0.4609,
сжатие `compress=3`), полный отчёт `metrics.json` (хеш датасета, разбиение, метрики всех
кандидатов, итоговые метрики на тесте) и человекочитаемый `metrics.md`. С этого момента сервис
может запускаться без повторного обучения.

**Файлы:** `models/phishing_model.joblib` (бинарный), `models/metrics.json` (234 строки),
`models/metrics.md` (39 строк).

---

## `ee54292` · 2026-11-27 04:40:32 (+07:00) · Добавила ML и Backend по своей роли

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 30 файлов, +4 202

Основной коммит backend-части: весь ML-конвейер и HTTP-сервис.

- **Контракт и разбор письма:** `features.py` (35 признаков, источник истины, строгая и
  мягкая валидация, ленивый вызов экстрактора из `src/`), `email_parser.py` (MIME и HTML в текст,
  без исполнения скриптов, тема письма включается в анализ).
- **Модель и её загрузка:** `model_store.py` (проверка схемы пакета, порядка признаков,
  порога, baseline и метаданных; прогноз и окклюзионное объяснение вклада признаков).
- **Сервисный слой:** `service.py` (загрузка модели при старте, деградированный режим,
  лимиты, счётчики, маппинг доменных ошибок), `config.py`, `errors.py`, `schemas.py`.
- **HTTP-слой:** `api.py` (маршруты `/check`, `/batch`, `/health`, `/status`, фабрика
  `create_app`, обработчики ошибок), `main.py` (запуск uvicorn).
- **Обучение:** `ml/dataset.py` (дедупликация и стратифицированное разбиение 70/15/15),
  `ml/models.py` (пять кандидатов), `ml/metrics.py` (метрики и подбор порога по F1),
  `ml/train.py` (сравнение, выбор по PR-AUC, переобучение на train+val, запись артефактов).
- **Проверка:** 5 файлов тестов (47 тестов) на контракт, модель, обучение и HTTP-слой;
  `samples/` с тремя `.eml` и скриптами отправки и сквозной проверки тестовой выборки.
- **Сопровождение:** `backend/README.md` на 479 строк, `requirements.txt`,
  `requirements-dev.txt`, `environment.yml`.

**Файлы:** `backend/README.md`, `backend/{__init__,api,config,email_parser,errors,features,main,model_store,schemas,service}.py`,
`backend/requirements.txt`, `backend/requirements-dev.txt`, `backend/environment.yml`,
`backend/ml/{__init__,dataset,metrics,models,train}.py`,
`backend/tests/{conftest,test_api,test_features,test_model,test_train}.py`,
`backend/samples/{README.md,send_email.py,evaluate_dataset.py,safe_email.eml,phishing_email.eml,phishing_multipart.eml}`.

---

## `a5da195` · 2026-11-24 23:55:10 (+07:00) · dataset for ML

**Автор:** Kaurova Daria `<etodeya@gmail.com>` · **Объём:** 8 файлов, +17 943

Добавлен датасет и код его подготовки. `emails_features.csv` содержит 17 512 писем с меткой
`Email Type` (Safe/Phishing) и 35 числовыми признаками (объём и структура текста, пунктуация,
ссылки и адреса, частоты ключевых слов). Скрипты: `extract_features.py` (извлечение признаков
из текста), `validate_features.py` (проверка контракта таблицы), `analyze_features.py`
(разведочный анализ), `visual_features.py` (графики). Плюс `feature_analysis.csv`, график
распределения восклицательных знаков и `.gitignore`, исключающий сырые данные и промежуточные
файлы.

**Файлы:** `.gitignore` (11), `data/processed/emails_features.csv` (17 513 строк),
`data/processed/feature_analysis.csv` (36), `data/processed/plots/exclamation_analysis.png`
(бинарный), `src/analyze_features.py` (46), `src/extract_features.py` (157),
`src/validate_features.py` (122), `src/visual_features.py` (58).

---

## `410b429` · 2026-11-20 00:26:23 (+07:00) · Отчёты

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 3 файла, переименования без изменения содержимого

Отчёты приведены к единым латинским именам: `Отчёт_что_такое_фишинг.docx` → `Phishing.docx`,
`отчет_план.docx` → `Plan.docx`, `Отчёт_безопасность.docx` → `Security.docx`. На этом коммите
`main` остановился до самого слияния 3 декабря.

**Файлы:** `reports/Phishing.docx`, `reports/Plan.docx`, `reports/Security.docx`
(переименования).

---

## `9556f3a` · 2026-11-20 00:22:57 (+07:00) · Отчёты

**Автор:** InsBonn `<2007kko@mail.ru>` · **Объём:** 4 файла, +1

Первый (корневой) коммит репозитория. Добавлены три docx-отчёта: «Предметная область»
(природа фишинга, методы детектирования, аномалии URL и структуры HTML), «Безопасность»
(модель угроз, выбор Docker вместо VM/облака, требования к изоляции) и «План реализации»
(Docker, GitHub, Python, FastAPI, CLI). README на этом этапе состоял из одной строки: описания
идеи проекта.

**Файлы:** `README.md` (+1), `reports/Отчёт_безопасность.docx`,
`reports/Отчёт_что_такое_фишинг.docx`, `reports/отчет_план.docx` (бинарные).
