"use strict";
const scenes = [...document.querySelectorAll("[data-scene]")];
let currentFrame = 0;
function showFrame(index) {
  currentFrame = index;
  document.querySelector(".artboard").dataset.stage = String(index);
  scenes.forEach((scene, position) => { scene.hidden = position !== index; });
  const scene = scenes[index];
  document.querySelector("[data-stage-label]").textContent = (index + 1) + " / " + scenes.length + " · " + scene.dataset.label;
  document.querySelector("[data-next]").textContent = scene.dataset.action;
  document.querySelector("[data-address]").textContent = index === 2 ? "kruzhok.example" : "Локальный просмотр";
  document.querySelectorAll("[data-frame]").forEach(button => {
    button.setAttribute("aria-pressed", String(Number(button.dataset.frame) === index));
  });
}
document.querySelector("[data-next]")?.addEventListener("click", () => showFrame((currentFrame + 1) % scenes.length));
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
const countdown = document.querySelector("[data-deadline]");
if (countdown && Number(countdown.dataset.deadline)>0) {
  const endsIn = Number(countdown.dataset.deadline)-Number(countdown.dataset.now);
  const started = performance.now();
  const digits = countdown.querySelectorAll("[data-unit]");
  function tick() {
    const remaining = Math.max(0, endsIn-Math.floor((performance.now()-started)/1000));
    const values = [Math.floor(remaining/86400), Math.floor(remaining/3600)%24, Math.floor(remaining/60)%60, remaining%60];
    digits.forEach((element,index) => { element.textContent = String(values[index]).padStart(2,"0"); });
    if (!remaining) {
      countdown.querySelector("[data-countdown-label]").textContent = "Обратный отсчёт завершён";
      clearInterval(timer);
    }
  }
  const timer = setInterval(tick,1000);
  tick();
}
const form = document.querySelector("#lead-form");
if (form) {
  const status = form.querySelector(".form-status");
  form.addEventListener("input",event => {
    event.target.removeAttribute("aria-invalid");
    const error = document.getElementById(event.target.name + "-error");
    if (error) error.textContent = "";
    if (event.target.name === "phone" && !form.elements.contact.value.trim()) {
      form.elements.contact.removeAttribute("aria-invalid");
      document.getElementById("contact-error").textContent = "";
    }
    status.textContent = "";
  });
  form.addEventListener("submit",async event => {
    event.preventDefault();
    const answers = new FormData(form);
    const data = Object.fromEntries(answers);
    data.types = answers.getAll("types");
    const errors = {};
    const contact = data.contact.trim();
    if (!contact && !data.phone.trim()) {
      errors.contact = "Оставьте email, имя в Telegram или номер телефона.";
    } else if (contact && !/^(?:[^\s@]+@[^\s@]+\.[^\s@]+|@[a-zA-Z][a-zA-Z0-9_]{4,31})$/.test(contact)) {
      errors.contact = "Укажите email или Telegram в формате @username.";
    }
    if (!data.types.length) errors.types = "Выберите хотя бы один тип проекта.";
    function showErrors(fields) {
      Object.entries(fields).forEach(([name,message]) => {
        const field = form.querySelector('[name="'+CSS.escape(name)+'"]');
        const error = document.getElementById(name + "-error");
        if (field && error) { field.setAttribute("aria-invalid","true"); error.textContent = message; }
      });
      form.querySelector("[aria-invalid=true]")?.focus();
    }
    if (Object.keys(errors).length) { showErrors(errors); return; }
    if (mode === "preview") {
      status.textContent = "Приём заявок доступен в серверной версии PromptHost.";
      return;
    }
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    status.textContent = "Отправляем…";
    try {
      const response = await fetch(form.action,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...data,...attribution,visit})});
      const result = await response.json();
      if (response.status === 422 && result.fields && Object.keys(result.fields).length) {
        showErrors(result.fields);
        status.textContent = "Проверьте отмеченные поля.";
        return;
      }
      if (!response.ok) throw new Error();
      status.textContent = "Заявка принята. Свяжемся с вами, когда откроем ранний доступ.";
      form.reset();
    } catch {
      status.textContent = "Не удалось отправить заявку. Проверьте поля и попробуйте ещё раз.";
    } finally { button.disabled = false; }
  });
}
