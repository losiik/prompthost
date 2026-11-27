"""Render indexable HTML for both the Russian host and the private static preview."""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
GUIDES = ["mcp-cursor", "mcp-claude-code", "mcp-codex"]
PAGES = ["/", *(f"/guides/{slug}/" for slug in GUIDES)]
LEGAL = {"/privacy/": "Политика обработки данных", "/consent/": "Согласие на обработку данных"}


def legal_page(path, legal_dir):
    name = LEGAL[path]
    if legal_dir:
        body = (Path(legal_dir) / (path.strip("/") + ".html")).read_text(encoding="utf-8")
    else:
        body = "<p>Сейчас доступна версия для проверки. Используйте вымышленный контакт, если хотите пройти форму.</p><p>Перед открытием раннего доступа здесь появятся сведения об операторе, целях и сроках обработки, порядке отзыва согласия и контакте для обращений.</p>"
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name} — PromptHost</title><meta name="description" content="{name} для участников раннего доступа PromptHost."><link rel="stylesheet" href="/assets/site.css"></head><body><header class="wrap topbar"><a class="brand" href="/"><i class="brand-mark"></i>PromptHost</a><a href="/#early">К форме заявки</a></header><main class="wrap legal"><h1>{name}</h1>{body}</main></body></html>'''


def render(path, origin, mode, legal_dir=None):
    if path in LEGAL:
        source = legal_page(path, legal_dir)
    elif path in PAGES:
        source = (PUBLIC / path.strip("/") / "index.html").read_text(encoding="utf-8")
    else:
        raise KeyError(path)
    title = re.search(r"<title>(.*?)</title>", source)[1]
    description = re.search(r'<meta name="description" content="([^"]+)"', source)[1]
    url = html.escape(origin.rstrip("/") + path, quote=True)
    image = html.escape(origin.rstrip("/") + "/assets/social.jpg", quote=True)
    meta = f'''<link rel="canonical" href="{url}">
<meta property="og:type" content="website"><meta property="og:locale" content="ru_RU"><meta property="og:site_name" content="PromptHost">
<meta property="og:title" content="{title}"><meta property="og:description" content="{description}"><meta property="og:url" content="{url}"><meta property="og:image" content="{image}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">'''
    if mode != "live" or path in LEGAL:
        meta += '<meta name="robots" content="noindex,follow">'
    if path.startswith("/guides/"):
        crumbs = [{"@type":"ListItem","position":1,"name":"PromptHost","item":origin+"/"},
                  {"@type":"ListItem","position":2,"name":title.split(" — ")[0],"item":origin+path}]
        meta += '<script type="application/ld+json">' + json.dumps({"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":crumbs},ensure_ascii=False) + '</script>'
    if mode == "live":
        source = re.sub(r'<p class="preview-note"[^>]*>.*?</p>', "", source)
    elif mode == "preview":
        source = source.replace("Предпросмотр формы. Используйте вымышленный контакт.", "Демонстрационная форма. Введите вымышленный контакт, чтобы проверить заполнение.")
    return source.replace('<html lang="ru">',f'<html lang="ru" data-mode="{mode}">').replace("</head>",meta+"</head>")


def sitemap(origin):
    urls = "".join(f"<url><loc>{html.escape(origin + path)}</loc></url>" for path in PAGES)
    return '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+urls+'</urlset>'


def robots(origin, mode):
    if mode != "live":
        return "User-agent: *\nDisallow: /\n"
    return f"User-agent: *\nDisallow: /api/\nSitemap: {origin}/sitemap.xml\n"
