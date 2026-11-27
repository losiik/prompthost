"use strict";
const frames = [
  ["Опубликуй мой каталог керамики", "Проект открыт в чате агента.", "Отправить запрос"],
  ["Подтвердить публикацию?", "Здесь агент покажет стоимость. Первые 14 дней — бесплатно.", "Подтвердить в примере"],
  ["Каталог опубликован", "Ваша ссылка: kruzhok.example", "Повторить пример"]
];
let currentFrame = 0;
function showFrame(index) {
  currentFrame = index;
  document.querySelector(".artboard").dataset.stage = String(index);
  const [command, reply, action] = frames[index];
  document.querySelector("[data-command]").textContent = command;
  document.querySelector("[data-reply]").textContent = reply;
  document.querySelector("[data-next]").textContent = action;
  document.querySelectorAll("[data-frame]").forEach(button => {
    button.setAttribute("aria-pressed", String(Number(button.dataset.frame) === index));
  });
}
document.querySelector("[data-next]")?.addEventListener("click", () => showFrame((currentFrame + 1) % frames.length));
document.querySelectorAll("[data-frame]").forEach(button => button.addEventListener("click", () => showFrame(Number(button.dataset.frame))));
document.querySelectorAll("[data-copy]").forEach(button => {
  button.addEventListener("click", async () => {
    const code = button.closest(".codebox").querySelector("code");
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = "Скопировано";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Текст выделен. Скопируйте его";
    }
  });
});
const mode = document.documentElement.dataset.mode || "preview";
const utmKeys = ["utm_source","utm_medium","utm_campaign","utm_content","utm_term"];
const search = new URLSearchParams(location.search);
let attribution = {};
let visit = "";
try {
  attribution = JSON.parse(sessionStorage.getItem("ph.source") || "{}");
  if (utmKeys.some(key => search.has(key))) {
    attribution = Object.fromEntries(utmKeys.filter(key => search.has(key)).map(key => [key,search.get(key).slice(0,100)]));
    sessionStorage.setItem("ph.source",JSON.stringify(attribution));
  }
  visit = sessionStorage.getItem("ph.visit") || crypto.randomUUID();
  sessionStorage.setItem("ph.visit",visit);
} catch { /* The form also works when session storage is unavailable. */ }
function track(event) {
  if (mode === "preview" || !visit) return;
  fetch("/api/events",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({event,visit,...attribution}),keepalive:true}).catch(() => {});
}
track("visit");
document.querySelectorAll('a[href$="#early"]').forEach(link => link.addEventListener("click",() => track("cta")));
const form = document.querySelector("#lead-form");
if (form) {
  const status = form.querySelector(".form-status");
  form.addEventListener("input",event => {
    event.target.removeAttribute("aria-invalid");
    const error = document.getElementById(event.target.name + "-error");
    if (error) error.textContent = "";
    status.textContent = "";
  });
  form.addEventListener("submit",async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const errors = {};
    if (!/^(?:[^\s@]+@[^\s@]+\.[^\s@]+|@[a-zA-Z][a-zA-Z0-9_]{4,31})$/.test(data.contact.trim())) errors.contact = "Укажите email или Telegram в формате @username.";
    if (data.project.trim().length < 5) errors.project = "Опишите проект в нескольких словах.";
    function showErrors(fields) {
      Object.entries(fields).forEach(([name,message]) => {
        const field = form.elements.namedItem(name);
        const error = document.getElementById(name + "-error");
        if (field && error) { field.setAttribute("aria-invalid","true"); error.textContent = message; }
      });
      form.querySelector("[aria-invalid=true]")?.focus();
    }
    if (Object.keys(errors).length) { showErrors(errors); return; }
    if (mode === "preview") {
      status.textContent = "Пример заполнен. В этой версии заявки не отправляются.";
      return;
    }
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    status.textContent = "Отправляем…";
    try {
      const response = await fetch(form.action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...data,...attribution,visit})});
      const result = await response.json();
      if (result.fields) showErrors(result.fields);
      if (!response.ok) throw new Error();
      status.textContent = mode === "local" ? "Тестовая заявка записана в локальную базу." : "Заявка принята. Напишем вам, когда откроем ранний доступ.";
      form.reset();
    } catch {
      status.textContent = "Не удалось отправить заявку. Проверьте поля и попробуйте ещё раз.";
    } finally { button.disabled = false; }
  });
}
