```javascript
const API_URL = "http://127.0.0.1:8000";

const textTab = document.getElementById("textTab");
const fileTab = document.getElementById("fileTab");
const textPanel = document.getElementById("textPanel");
const filePanel = document.getElementById("filePanel");

const emailText = document.getElementById("emailText");
const emailFile = document.getElementById("emailFile");
const fileName = document.getElementById("fileName");

const checkButton = document.getElementById("checkButton");
const message = document.getElementById("message");
const result = document.getElementById("result");

let selectedMode = "text";
let uploadedText = "";

function setMode(mode) {
  selectedMode = mode;

  textTab.classList.toggle("active", mode === "text");
  fileTab.classList.toggle("active", mode === "file");

  textPanel.hidden = mode !== "text";
  filePanel.hidden = mode !== "file";

  message.textContent = "";
  result.hidden = true;
}

textTab.addEventListener("click", () => setMode("text"));
fileTab.addEventListener("click", () => setMode("file"));

emailFile.addEventListener("change", async () => {
  const file = emailFile.files[0];

  uploadedText = "";

  if (!file) {
    fileName.textContent = "Файл не выбран";
    return;
  }

  const allowedExtensions = [".eml", ".txt", ".html", ".htm"];
  const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));

  if (!allowedExtensions.includes(extension)) {
    message.textContent = "Неподдерживаемый формат файла.";
    emailFile.value = "";
    fileName.textContent = "Файл не выбран";
    return;
  }

  if (file.size > 2 * 1024 * 1024) {
    message.textContent = "Файл слишком большой. Максимум — 2 МБ.";
    emailFile.value = "";
    fileName.textContent = "Файл не выбран";
    return;
  }

  try {
    uploadedText = await file.text();
    fileName.textContent = file.name;
    message.textContent = "Файл загружен. Можно начинать проверку.";
  } catch {
    message.textContent = "Не удалось прочитать файл.";
  }
});

async function checkApi() {
  const status = document.getElementById("apiStatus");

  try {
    const response = await fetch(`${API_URL}/status`);
    const data = await response.json();

    if (!response.ok) {
      throw new Error("API недоступен");
    }

    status.textContent = data.ready
      ? "API: модель готова"
      : "API: модель не готова";
  } catch {
    status.textContent = "API: нет соединения";
  }
}

function showResult(data) {
  result.hidden = false;

  const verdict = document.getElementById("verdict");
  const details = document.getElementById("details");
  const explanations = document.getElementById("explanations");
  const warnings = document.getElementById("warnings");

  verdict.textContent = data.is_phishing
    ? "Обнаружены признаки фишинга"
    : "Письмо выглядит безопасным";

  verdict.style.color = data.is_phishing ? "#ed4245" : "#57f287";

  details.textContent =
    `Вердикт: ${data.verdict} | ` +
    `Оценка риска: ${(data.score * 100).toFixed(1)}% | ` +
    `Уверенность: ${(data.confidence * 100).toFixed(1)}% | ` +
    `Порог: ${data.threshold} | ` +
    `Версия модели: ${data.model_version}`;

  explanations.replaceChildren();

  for (const item of data.explanations || []) {
    const li = document.createElement("li");
    li.textContent =
      `${item.name}: ${item.value} — ${item.direction === "increases_phishing_risk"
        ? "увеличивает риск"
        : "снижает риск"} (вклад: ${item.contribution})`;
    explanations.appendChild(li);
  }

  warnings.replaceChildren();

  for (const warning of data.warnings || []) {
    const li = document.createElement("li");
    li.textContent = typeof warning === "string"
      ? warning
      : JSON.stringify(warning);
    warnings.appendChild(li);
  }
}

checkButton.addEventListener("click", async () => {
  let text = "";

  if (selectedMode === "text") {
    text = emailText.value.trim();
  } else {
    text = uploadedText.trim();
  }

  if (!text) {
    message.textContent = "Сначала добавь текст письма или выбери файл.";
    return;
  }

  checkButton.disabled = true;
  checkButton.textContent = "Проверяем...";
  message.textContent = "Отправляем письмо на анализ...";
  result.hidden = true;

  try {
    const response = await fetch(`${API_URL}/check`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        email_text: text,
        include_explanation: true,
        top_k: 5
      })
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || data.code || "Ошибка проверки");
    }

    showResult(data);
    message.textContent = "Проверка завершена.";
  } catch (error) {
    message.textContent = `Ошибка: ${error.message}. Проверь, запущен ли API.`;
  } finally {
    checkButton.disabled = false;
    checkButton.textContent = "Проверить письмо";
  }
});

checkApi();
```
