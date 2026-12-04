# CHANGELOG: PhishNet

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
