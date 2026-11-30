"""The choices used by the form, request validation and operator view."""
from html import escape

QUESTIONS = {
    "types": ("Что хотите разместить?", {
        "landing": "Сайт или лендинг", "bot": "Telegram-бот", "saas": "SaaS или веб-приложение", "other": "Другое",
    }),
    "first": ("Это ваш первый проект с ИИ?", {"yes": "Да, первый", "no": "Уже делал проекты"}),
    "role": ("Чем вы занимаетесь?", {
        "business": "Предпринимательство", "development": "Разработка", "design": "Дизайн",
        "product": "Продукт или маркетинг", "education": "Учёба или преподавание", "other": "Другое",
    }),
    "ready": ("На какой стадии проект?", {"yes": "Готов к публикации", "no": "Ещё собираю", "idea": "Пока есть идея"}),
}


def fieldsets():
    groups = []
    for key, (question, choices) in QUESTIONS.items():
        multiple = key == "types"
        controls = "".join(
            f'<label><input type="{"checkbox" if multiple else "radio"}" name="{key}" value="{value}"'
            f' {"" if multiple else "required"}> {escape(label)}</label>' for value, label in choices.items()
        )
        hint = '<small>Можно выбрать несколько</small>' if multiple else ""
        groups.append(f'<fieldset class="survey-group"><legend>{question}</legend>{hint}'
                      f'<div class="survey-options">{controls}</div>'
                      f'<small class="error" id="{key}-error"></small></fieldset>')
    return "\n".join(groups)


def validate(answers):
    errors = {}
    kinds = answers.get("types")
    if not isinstance(kinds, list) or not kinds or len(kinds) > len(QUESTIONS["types"][1]) or any(
        not isinstance(k, str) or k not in QUESTIONS["types"][1] for k in kinds
    ):
        errors["types"] = "Выберите хотя бы один тип проекта."
    for key in ("first", "role", "ready"):
        if not isinstance(answers.get(key), str) or answers[key] not in QUESTIONS[key][1]:
            errors[key] = "Выберите один вариант."
    return errors
