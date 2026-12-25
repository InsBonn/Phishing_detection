import os
from html import escape
from pathlib import Path

import requests
import streamlit as st

API = os.getenv("PHISHNET_API_URL", "http://127.0.0.1:8000").rstrip("/")
TEXT = {"txt", "eml", "htm", "html"}
DOCS = ["pdf", "docx", "png", "jpg", "jpeg"]


LABELS = {
    "char_count": "Символы",
    "word_count": "Слова",
    "line_count": "Строки",
    "empty_line_count": "Пустые строки",
    "avg_word_length": "Средняя длина слова",
    "unique_word_ratio": "Доля уникальных слов",
    "digit_count": "Цифры",
    "digit_ratio": "Доля цифр",
    "uppercase_count": "Заглавные буквы",
    "uppercase_ratio": "Доля заглавных букв",
    "exclamation_count": "Восклицательные знаки",
    "exclamation_per_100_words": "Восклицательные знаки на 100 слов",
    "question_count": "Вопросительные знаки",
    "question_per_100_words": "Вопросительные знаки на 100 слов",
    "url_count": "Ссылки",
    "url_char_count": "Символы в ссылках",
    "avg_url_length": "Средняя длина ссылки",
    "url_per_100_words": "Ссылки на 100 слов",
    "url_char_ratio": "Доля символов в ссылках",
    "email_address_count": "Адреса электронной почты",
    "email_per_100_words": "Адреса электронной почты на 100 слов",
    "total_keyword_count": "Ключевые слова",
    "total_keyword_per_100_words": "Ключевые слова на 100 слов",
    "urgency_keyword_count": "Слова о срочности",
    "urgency_keyword_per_100_words": "Слова о срочности на 100 слов",
    "verification_keyword_count": "Слова о подтверждении",
    "verification_keyword_per_100_words": "Слова о подтверждении на 100 слов",
    "credentials_keyword_count": "Слова об учётных данных",
    "credentials_keyword_per_100_words": "Слова об учётных данных на 100 слов",
    "financial_keyword_count": "Финансовые термины",
    "financial_keyword_per_100_words": "Финансовые термины на 100 слов",
    "threat_keyword_count": "Слова с угрозами",
    "threat_keyword_per_100_words": "Слова с угрозами на 100 слов",
    "reward_keyword_count": "Слова о вознаграждении",
    "reward_keyword_per_100_words": "Слова о вознаграждении на 100 слов",
}


def notice(kind, message):
    role = "alert" if kind == "error" else "status"
    st.html(f'<div role="{role}" class="ph-notice ph-{kind}">{escape(str(message))}</div>')


def show_features(result, limit):
    items = result.get("explanations") or []
    if not items:
        notice("info", "Сервер не вернул объяснение для этого результата.")
        return
    st.markdown("#### Влияние признаков")
    st.caption("Изменение оценки риска в процентных пунктах (п. п.) относительно базового значения каждого признака. Эти изменения не складываются.")
    rows = []
    for index, item in enumerate(items[:limit], 1):
        name = item["name"]
        label = escape(LABELS.get(name, name))
        value = float(item["value"])
        formatted = f"{value:.2%}" if name.endswith("_ratio") else f"{value:,.3f}".rstrip("0").rstrip(".").replace(",", " ")
        delta = 100 * float(item["contribution"])
        amount = f"{delta:+.2f}" if abs(delta) >= 0.005 else ("+<0.01" if delta > 0 else "−<0.01" if delta < 0 else "0")
        color = "#ba263c" if delta > 0 else "#087755" if delta < 0 else "#53617b"
        rows.append(
            f'<div class="ex-row"><div>{index}. {label}<div class="ex-note">Значение: {formatted}</div></div>'
            f'<strong style="color:{color}">{escape(amount)} п. п.</strong></div>'
        )
    st.markdown("".join(rows), unsafe_allow_html=True)


def post(route, **kwargs):
    response = requests.post(API + route, timeout=(5, 180), **kwargs)
    data = response.json()
    if not response.ok:
        detail = data.get("detail") or data.get("message")
        raise ValueError(detail if isinstance(detail, str) else f"Проверьте данные. Ошибка {response.status_code}")
    return data


def check_text(text, top_k):
    if not text.strip():
        raise ValueError("Введите текст письма или выберите непустой файл.")
    return post("/check", json={"email_text": text, "include_explanation": True, "top_k": top_k})


def decode(file):
    try:
        return file.getvalue().decode("utf-8-sig")
    except UnicodeDecodeError:
        return file.getvalue().decode("cp1251")


def analyze(mode, text, files, top_k):
    if mode == "Текст":
        return [("Текст письма", check_text(text, top_k))], []
    if not files:
        raise ValueError("Сначала добавьте файл.")
    if len(files) > 10 or any(f.size > 10485760 for f in files):
        raise ValueError("Можно выбрать до 10 файлов размером до 10 МБ каждый.")
    form = {"include_explanation": "true", "top_k": str(top_k)}
    if mode == "CSV":
        f = files[0]
        form["mode"] = "text"
        data = post("/check/csv", files={"file": (f.name, f.getvalue(), "text/csv")}, data=form)
        return [(f"Запись {i}", r) for i, r in enumerate(data["results"], 1)], data.get("warnings", [])
    results = [None] * len(files)
    batch, positions = [], []
    for i, f in enumerate(files):
        if Path(f.name).suffix.lower()[1:] in TEXT:
            results[i] = (f.name, check_text(decode(f), top_k))
        else:
            batch.append(("files", (f.name, f.getvalue(), f.type)))
            positions.append(i)
    if batch:
        data = post("/check/files", files=batch, data=form)
        for i, item in zip(positions, data["results"], strict=True):
            results[i] = (item["filename"], item["result"])
    return results, []


st.set_page_config(page_title="PhishNet", page_icon="✉", layout="wide")
st.markdown("""
<style>
.stApp,header[data-testid="stHeader"]{background:#f1f5fc;color:#141b31;color-scheme:light}
.block-container{max-width:1180px;padding-top:4rem}
.brand{font:bold 36px system-ui;letter-spacing:-1.4px;display:flex;align-items:center;gap:12px}
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stLayoutWrapper"]:has(>div[data-testid="stVerticalBlock"][style*="border"]){border-radius:18px}
div[class*="st-key-panel"]{background:white;border:1px solid #dae1ed;border-radius:18px;padding:24px;box-shadow:0 6px 24px #26396908}
.stButton button{background:#e8edf6;color:#17203b;border:0;border-radius:8px;min-height:46px}
.stButton button[kind="primary"]{background:#474de0;color:white}
.stButton button:hover{box-shadow:inset 0 0 0 2px #686df0}
[data-testid="stFileUploaderDropzone"]{background:#f6f8ff;border:2px dashed #6972ec;padding:24px 12px}
[data-testid="stWidgetLabel"] p,.stApp h2{color:#141b31}
.stApp textarea,.stApp input{background:#f6f8ff;color:#141b31;caret-color:#474de0}
.risk{text-align:center;padding:20px 0;font:700 22px system-ui;overflow-wrap:anywhere}
.ring{margin:28px auto;width:min(225px,80%);aspect-ratio:1;border-radius:50%;display:grid;place-items:center}
.ring b{background:white;border-radius:50%;width:85%;aspect-ratio:1;display:grid;place-items:center;font-size:clamp(28px,4vw,47px)}
.stApp :is(textarea,input)::placeholder{color:#586783!important;opacity:1!important;-webkit-text-fill-color:#586783!important}
.stApp :is([data-baseweb="textarea"],[data-baseweb="input"],[data-baseweb="base-input"]){background:#f6f8ff!important;border-color:#bac6df!important;border-radius:9px}
.stApp :is([data-baseweb="textarea"],[data-baseweb="input"]):focus-within{outline:2px solid #474de0;outline-offset:1px}
.stApp :is(textarea,input){-webkit-text-fill-color:#141b31}
.stApp [data-testid="stFileUploader"] :is(section,small,span,p,div,svg){color:#354461!important;opacity:1}
.stApp [data-testid="stFileUploader"] section button{background:#474de0!important;color:#fff!important;border:1px solid #474de0!important;border-radius:8px;font-weight:600}
.stApp [data-testid="stFileUploader"] section button *{color:white!important}
.stApp [data-testid="stFileUploader"] section button:hover{background:#3539ba!important}
.stApp [data-testid="stFileUploader"] button:focus-visible{outline:3px solid #8288ff;outline-offset:3px}
.stApp [data-testid="stButton"] button p{color:inherit!important;font-size:16px;font-weight:600}
.stApp [data-testid="stButton"] button:disabled{opacity:1!important;color:#fff!important;background:#474de0!important;-webkit-text-fill-color:white}
.stApp [data-baseweb="select"]>div,.stApp [data-baseweb="select"]>div *,.stApp [data-testid="stExpander"] summary,.stApp [data-testid="stExpander"] summary p{background:#f6f8ff!important;color:#17203b!important;border-color:#bac6df!important}
.stApp [data-testid="stFileUploaderFile"] button{background:#edf1fb!important;color:#253454!important}

.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"]{background:#fff!important;border:1px solid #cbd5ea!important;box-shadow:none!important;color:#17203b!important}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] :is(div,span,small,p,svg){color:#354461!important;-webkit-text-fill-color:currentColor!important}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] [data-testid="stFileChipName"]{color:#141b31!important;font-weight:600}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] button{background:#e8edff!important;border:0!important;color:#303ba6!important}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] button:hover{background:#d6defd!important}
.ex-row{display:flex;align-items:center;justify-content:space-between;gap:12px;border-top:1px solid #dfe5f1;padding:12px 0;color:#192342;font-weight:600}
.ex-row strong{white-space:nowrap;font-variant-numeric:tabular-nums}
.ex-note{font-size:14px;line-height:1.45;color:#52617d;font-weight:400}
.stApp [data-testid="stCheckbox"] label p,.stApp h4{color:#17203b!important}
.stApp [data-testid="stCheckbox"] label>div:first-child{border:1px solid #7283ae;border-radius:20px}
.stApp [data-testid="stSelectbox"] [data-baseweb="select"],
.stApp [data-testid="stSelectbox"] [data-baseweb="select"] *,
.stApp [data-testid="stSelectbox"] :is(button,[role="button"],[role="combobox"],select,svg){
 color-scheme:light!important;background:#f6f8ff!important;color:#17203b!important;border-color:#bac6df!important
}
.stApp [data-testid="stSelectbox"] svg{fill:currentColor!important}
:is([data-baseweb="popover"],[data-baseweb="menu"],[data-baseweb="select-dropdown"],[role="listbox"],[data-testid="stSelectboxVirtualDropdown"]),
:is([data-baseweb="popover"],[data-baseweb="menu"],[data-baseweb="select-dropdown"],[role="listbox"],[data-testid="stSelectboxVirtualDropdown"]) *{
 color-scheme:light!important;background-color:#fff!important;color:#17203b!important;border-color:#dbe2f1!important;scrollbar-color:#a6b5d3 #f6f8ff
}
body :is([role="option"],[data-baseweb="menu-item"],[data-testid="stSelectboxVirtualDropdown"] li):is(:hover,:focus,[data-highlighted],[aria-selected="true"]),
body :is([role="option"],[data-baseweb="menu-item"],[data-testid="stSelectboxVirtualDropdown"] li):is(:hover,:focus,[data-highlighted],[aria-selected="true"]) *{
 background-color:#e8edff!important;color:#303ba6!important
}
body [role="option"][aria-selected="true"]{font-weight:700;box-shadow:inset 3px 0 #474de0}

.mail-preview{background:#f5f7ff!important;color:#192746!important;-webkit-text-fill-color:#192746;border:1px solid #c5d0e7;border-radius:10px;padding:16px;max-height:300px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55;font-size:15px;scrollbar-color:#8797ba #edf1fc}
.stApp [data-testid="stCheckbox"] :is(.e1hn2pbo7,label>div:first-of-type:not(:has(input))){background:#596985!important;border:0!important;border-radius:24px!important}
.stApp [data-testid="stCheckbox"]:is([data-selected],:has(input:checked)) :is(.e1hn2pbo7,label>div:first-of-type:not(:has(input))){background:#4147da!important}
.stApp [data-testid="stCheckbox"] :is(.e1hn2pbo8,label>div:first-of-type:not(:has(input))>div:first-child){background:white!important;box-shadow:0 1px 3px #16244855}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] [data-testid="stFileChipDeleteBtn"] button{position:relative;width:28px!important;height:28px!important;min-width:28px!important;border-radius:50%!important;background:#384899!important;color:white!important;padding:0!important;cursor:pointer}
.stApp [data-testid="stFileUploader"] [data-testid="stFileChip"] [data-testid="stFileChipDeleteBtn"] button:hover{background:#b52540!important}
.stApp [data-testid="stFileChipDeleteBtn"] button>*{opacity:0!important}
.stApp [data-testid="stFileChipDeleteBtn"] button::before,.stApp [data-testid="stFileChipDeleteBtn"] button::after{content:"";position:absolute;top:calc(50% - 1px);left:calc(50% - 7px);width:14px;height:2px;background:#fff;border-radius:2px;transform:rotate(45deg);pointer-events:none}
.stApp [data-testid="stFileChipDeleteBtn"] button::after{transform:rotate(-45deg)}

.ph-notice{padding:14px 16px;border:1px solid;border-radius:10px;font-size:15px;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere;-webkit-text-fill-color:currentColor;color-scheme:light}
.ph-warning{background:#fff8e6!important;color:#684500!important;border-color:#ecd28e}
.ph-info{background:#eef4ff!important;color:#243f80!important;border-color:#bdcff5}
.ph-error{background:#fff1f2!important;color:#972339!important;border-color:#f5bcc6}
</style>
<div class="brand"><svg width="44" height="48" viewBox="0 0 44 48" fill="none" stroke="#474de0" stroke-width="3" stroke-linejoin="round"><path d="M22 3L41 10V23Q41 38 22 45Q3 38 3 23V10Z"/><rect x="12" y="16" width="20" height="14" rx="2"/><path d="M12 17L22 24L32 17"/></svg>PhishNet</div>
""", unsafe_allow_html=True)
st.header("Проверка письма")
state = st.session_state
state.setdefault("mode", "Текст")
state.setdefault("version", 0)


def reset(mode):
    state.mode = mode
    state.version += 1
    state.pop("report", None)


def invalidate():
    state.pop("report", None)


mode = state.mode
key = str(state.version)
left, right = st.columns([1.2, 1], gap="medium")
with left, st.container(key="panel_input"):
    for col, label in zip(st.columns(3), ["Текст", "Файлы", "CSV"]):
        col.button(label, type="primary" if label == mode else "secondary", width="stretch",
                   on_click=reset, args=(label,), disabled=label == mode)
    files, text = [], ""
    if mode == "Текст":
        text = st.text_area("Текст письма", height=250, placeholder="Вставьте письмо сюда…",
                            key="text"+key, on_change=invalidate)
    elif mode == "Файлы":
        files = st.file_uploader("Добавить файлы · до 10 файлов по 10 МБ", type=DOCS+sorted(TEXT), max_upload_size=10,
                                 accept_multiple_files=True, key="files"+key, on_change=invalidate)
        for f in files:
            ext = Path(f.name).suffix.lower()[1:]
            if ext in TEXT and f.size <= 10485760:
                with st.expander("Просмотр · " + f.name):
                    preview = f.getvalue()[:3000].decode("utf-8-sig", errors="replace")
                    st.html(f'<div class="mail-preview" tabindex="0">{escape(preview)}</div>')
            elif ext in {"jpg", "jpeg", "png"} and f.size <= 10485760:
                with st.expander("Просмотр · " + f.name):
                    try:
                        from PIL import Image
                        from io import BytesIO
                        with Image.open(BytesIO(f.getvalue())) as im:
                            if im.width * im.height <= 16000000:
                                im.thumbnail((400, 300))
                                st.image(im)
                            else:
                                notice("info", "Изображение слишком большое для предпросмотра.")
                    except (OSError, ValueError, Image.DecompressionBombError):
                        notice("warning", "Предпросмотр недоступен.")
    else:
        f = st.file_uploader("Таблица CSV", type=["csv"], max_upload_size=10, key="csv"+key, on_change=invalidate)
        files = [f] if f else []
    top_k = st.selectbox("Сколько признаков показать (топ‑k)", range(1, 21), index=4,
                         key="top_k")
    first, second = st.columns([3, 2])
    run = first.button("Проверить", type="primary", width="stretch")
    second.button("Очистить", width="stretch", on_click=reset, args=(mode,))
    if run:
        invalidate()
        try:
            with st.spinner("Проверяем…"):
                state.report = analyze(mode, text, files, 20)
        except requests.Timeout:
            notice("error", "Сервер не успел ответить. Попробуйте проверить меньше файлов.")
        except requests.RequestException:
            notice("error", "Не удалось получить ответ PhishNet. Проверьте запуск сервера в Docker.")
        except UnicodeError:
            notice("error", "Сохраните текстовый файл в UTF-8.")
        except ValueError as error:
            notice("error", str(error))
        except (KeyError, TypeError):
            notice("error", "Сервер вернул неожиданный формат данных.")

with right, st.container(key="panel_result"):
    rows, warnings = state.get("report", ([], []))
    for warning in warnings:
        notice("warning", warning)
    if not rows:
        st.markdown('<div class="risk" style="color:#66728b">Результат проверки<div class="ring" style="background:#edf0fa"><b>—</b></div></div>', unsafe_allow_html=True)
        if "report" in state:
            notice("info", "В таблице нет записей для проверки.")
    else:
        i = 0
        if len(rows) > 1:
            i = st.selectbox("Результаты", range(len(rows)), format_func=lambda j: f"{j+1}. {rows[j][0]} · {rows[j][1]['score']:.1%}")
        name, result = rows[i]
        risk = result["is_phishing"]
        color = "#d32d42" if risk else "#13805b"
        verdict = "Возможен фишинг" if risk else "Фишинг не выявлен"
        percent = round(result["score"] * 100, 1)
        st.markdown(f'<div class="risk">{escape(name)}<div class="ring" style="background:conic-gradient({color} {percent}%,#e6eaf2 0)"><b style="color:{color}">{percent:g}%</b></div><span style="color:{color}">{verdict}</span></div>', unsafe_allow_html=True)
        for warning in result.get("warnings", []):
            notice("warning", warning)
        state.visible_features = st.toggle("Показывать признаки", value=state.get("visible_features", True), key="features_toggle")
        if state.visible_features:
            show_features(result, top_k)
