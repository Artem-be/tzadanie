"use strict";

const form = document.querySelector("#receipt-form");
const feedback = document.querySelector("#feedback");
const dialog = document.querySelector("#success-dialog");
const qrBox = document.querySelector("#qr-box");
const submit = form.querySelector("[type=submit]");
const fields = ["purchased_at", "fn", "fd", "fp", "amount", "photo_upload"];
const fiscal = {fn: /^[0-9]{16}$/, fd: /^[0-9]{1,10}$/, fp: /^[0-9]{1,10}$/};
const amountPattern = /^[0-9]{1,10}([.,][0-9]{1,2})?$/;
form.noValidate = true;
qrBox.hidden = false;

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return false;
  const utc = new Date(value + ":00Z");
  return Number.isFinite(utc.valueOf()) && utc.toISOString().slice(0, 16) === value;
}

function validate(name) {
  const field = form.elements[name];
  const value = field.value.trim();
  if (name === "photo_upload") {
    const file = field.files[0];
    if (file && file.size > 5 * 1024 * 1024) return "Фото должно весить не более 5 МБ.";
    if (file && file.type && !["image/jpeg", "image/png"].includes(file.type)) return "Выберите JPEG или PNG.";
    return "";
  }
  if (!value) return "Заполните это поле.";
  if (name in fiscal && !fiscal[name].test(value)) {
    return name === "fn" ? "Введите 16 цифр ФН." : "Введите от 1 до 10 цифр.";
  }
  if (name === "amount") {
    if (!amountPattern.test(value)) return "Введите сумму цифрами, не более двух знаков после запятой.";
    if (Number(value.replace(",", ".")) < 1000) return "Минимальная сумма покупки — 1 000 ₽.";
  }
  if (name === "purchased_at") {
    if (!validDate(value)) return "Введите корректную дату и время.";
    const day = value.slice(0, 10);
    if (day < form.dataset.start || day > form.dataset.end) return "Дата покупки должна входить в период акции.";
  }
  return "";
}

function fieldError(name, message) {
  const field = form.elements[name];
  field.setAttribute("aria-invalid", String(Boolean(message)));
  document.getElementById("error-" + name).textContent = message;
  if (message && field.closest("details")) field.closest("details").open = true;
}

function notice(message, kind = "") {
  feedback.className = ("notice " + kind).trim();
  feedback.textContent = message;
}

for (const name of fields) {
  const input = form.elements[name];
  input.addEventListener("input", () => {
    if (input.getAttribute("aria-invalid") === "true") fieldError(name, validate(name));
  });
}

document.querySelector("#qr-apply").addEventListener("click", () => {
  const input = document.querySelector("#qr-line");
  const result = document.querySelector("#qr-result");
  const raw = input.value.trim();
  const separator = raw.indexOf("?");
  const params = new URLSearchParams(separator < 0 ? raw : raw.slice(separator + 1));
  const keys = ["t", "s", "fn", "i", "fp"];
  const t = params.get("t") || "";
  const match = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})([0-5]\d)?$/.exec(t);
  const date = match && match[1] + "-" + match[2] + "-" + match[3] + "T" + match[4] + ":" + match[5];
  if (keys.some(key => params.getAll(key).length !== 1) || !date || !validDate(date)
      || !amountPattern.test(params.get("s")) || !fiscal.fn.test(params.get("fn"))
      || !fiscal.fd.test(params.get("i")) || !fiscal.fp.test(params.get("fp"))) {
    input.setAttribute("aria-invalid", "true");
    result.textContent = "Проверьте строку. Нужны дата t, сумма s и цифровые реквизиты fn, i, fp.";
    input.focus();
    return;
  }
  input.setAttribute("aria-invalid", "false");
  const values = {purchased_at: date, amount: params.get("s"), fn: params.get("fn"),
                  fd: params.get("i"), fp: params.get("fp")};
  for (const [name, value] of Object.entries(values)) {
    form.elements[name].value = value;
    fieldError(name, validate(name));
  }
  result.textContent = "Поля заполнены. Сверьте данные с чеком.";
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (submit.disabled) return;
  document.querySelector("#after-submit").hidden = true;
  notice("");
  for (const name of fields) fieldError(name, validate(name));
  const invalid = form.querySelector("[aria-invalid=true]:not(#qr-line)");
  if (invalid) {
    notice("Проверьте выделенные поля.", "failure");
    invalid.focus();
    return;
  }
  submit.disabled = true;
  submit.textContent = "Отправляем…";
  try {
    const response = await fetch(form.action, {method: "POST", body: new FormData(form),
      headers: {Accept: "application/json"}, credentials: "same-origin"});
    if (!response.headers.get("content-type")?.includes("application/json")) {
      notice(response.status === 403 ? "Сессия устарела. Обновите страницу и повторите отправку."
        : "Сервис временно недоступен. Данные сохранены в форме.", "failure");
      return;
    }
    const data = await response.json();
    if (!response.ok) {
      for (const name of fields) {
        if (data.errors?.[name]) fieldError(name, data.errors[name].map(e => e.message).join(" "));
      }
      notice(data.errors?.__all__?.map(e => e.message).join(" ") || data.message || "Проверьте выделенные поля.", "failure");
      form.querySelector("[aria-invalid=true]:not(#qr-line)")?.focus();
      return;
    }
    form.reset();
    qrBox.open = false;
    form.querySelector(".upload").open = false;
    document.querySelector("#qr-result").textContent = "";
    notice(data.message, "success");
    document.querySelector("#after-submit").hidden = false;
    document.querySelector("#success-message").textContent = data.message;
    dialog.showModal();
  } catch {
    notice("Не удалось получить ответ. Проверьте соединение и историю чеков перед повторной отправкой.", "failure");
  } finally {
    submit.disabled = false;
    submit.textContent = "Зарегистрировать чек";
  }
});

document.querySelector("#another").addEventListener("click", () => {
  dialog.close();
  notice("");
  document.querySelector("#after-submit").hidden = true;
  form.elements.purchased_at.focus();
});

