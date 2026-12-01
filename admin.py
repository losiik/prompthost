"""Password login and a read-only, paginated inbox for the landing operator."""
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import timezone
from psycopg.rows import dict_row
from html import escape
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs

from survey import QUESTIONS
from storage import connect

COOKIE = "ph_admin"
TTL = 8 * 3600


def page(title, content):
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>{title} — PromptHost</title><link rel="stylesheet" href="/assets/site.css"></head>
<body class="admin"><header class="wrap topbar"><a href="/" class="brand"><i class="brand-mark"></i>PromptHost</a>
<span>Ранний доступ</span></header><main class="wrap admin-main"><h1>{title}</h1>{content}</main></body></html>'''


def login_form(error=""):
    return page("Вход в админку",f'''<form class="login-form" action="/admin/login" method="post">
<label for="login">Логин</label><input id="login" name="login" autocomplete="username" required maxlength="256">
<label for="password">Пароль</label><input id="password" name="password" type="password" autocomplete="current-password" required maxlength="1024">
<span class="error" role="alert">{error}</span><button class="button primary">Войти</button></form>''')


def inbox(db, query):
    try:
        offset_page = max(1, int(parse_qs(query).get("page",["1"])[0]))
    except ValueError:
        offset_page = 1
    total = db.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    last = max(1,(total+49)//50)
    current = min(offset_page,last)
    records = db.cursor(row_factory=dict_row)
    records.execute("SELECT * FROM leads ORDER BY id DESC LIMIT 50 OFFSET %s", ((current-1)*50,))
    rows = []
    for row in records:
        answers = json.loads(row["profile"] or "{}")
        kinds = ", ".join(QUESTIONS["types"][1].get(x,x) for x in answers.get("types",[]))
        source = json.loads(row["source"])
        contact = row["contact"] if row["contact"] != row["phone"] else "—"
        cells = (row["created"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M"), contact, row["phone"] or "—", kinds or row["project"],
                 QUESTIONS["first"][1].get(answers.get("first"),"—"), QUESTIONS["role"][1].get(answers.get("role"),"—"),
                 QUESTIONS["ready"][1].get(row["ready"],"—"), " · ".join(source.get(k,"") for k in ("utm_source","utm_content") if source.get(k)) or "Прямой заход")
        rows.append("<tr>"+"".join(f"<td>{escape(value)}</td>" for value in cells)+"</tr>")
    headings = ("Дата (UTC)","Email / Telegram","Телефон","Проект","Первый проект","Занятие","Готовность","Источник")
    table = ('<div class="inbox-scroll"><table><thead><tr>'+"".join("<th>"+h+"</th>" for h in headings)+
             "</tr></thead><tbody>"+"".join(rows)+"</tbody></table></div>") if rows else "<p>Здесь появится первая заявка.</p>"
    links = []
    if current > 1:
        links.append(f'<a href="?page={current-1}">Назад</a>')
    if current < last:
        links.append(f'<a href="?page={current+1}">Дальше</a>')
    toolbar = f'<div class="admin-bar"><b>Всего заявок: {total}</b><form method="post" action="/admin/logout"><button>Выйти</button></form></div>'
    return page("Заявки",toolbar+table+'<nav class="admin-pages">'+" ".join(links)+"</nav>")


def handle(path, environ, send, origin, post_origins):
    private = [("Cache-Control","no-store"),("X-Robots-Tag","noindex"),("X-Frame-Options","DENY")]
    def respond(status, content="", extra=()):
        return send(status,content,"text/html; charset=utf-8",[*private,*extra])
    def redirect(where, extra=()):
        return respond(303,extra=[("Location",where),*extra])
    login = os.getenv("ADMIN_LOGIN","")
    password = os.getenv("ADMIN_PASSWORD","")
    if not login or not password:
        return respond(503,page("Вход недоступен","<p>Задайте логин и пароль администратора в окружении сервера.</p>"))
    method = environ["REQUEST_METHOD"]
    if method == "POST" and environ.get("HTTP_ORIGIN") not in post_origins:
        return respond(403)
    now = int(time.time())
    cookie = SimpleCookie()
    try:
        cookie.load(environ.get("HTTP_COOKIE",""))
    except CookieError:
        cookie.clear()
    presented = cookie[COOKIE].value if COOKIE in cookie else ""
    # Binding token digests to the configured credentials invalidates sessions on rotation.
    def digest(token):
        return hmac.new(password.encode(), (login+"\0"+token).encode(),hashlib.sha256).hexdigest()
    suffix = "; Path=/admin; HttpOnly; SameSite=Strict" + ("; Secure" if origin.startswith("https://") else "")
    with connect() as db:
        if path == "/admin/login":
            if method in ("GET","HEAD"):
                return respond(200,login_form())
            if method != "POST":
                return respond(405)
            try:
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 < length <= 8192:
                    return respond(400)
                fields = parse_qs(environ["wsgi.input"].read(length).decode(),max_num_fields=4)
            except (ValueError,UnicodeError):
                return respond(400)
            client = hashlib.sha256(environ.get("REMOTE_ADDR","local").encode()).hexdigest()
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))",(client,))
            db.execute("DELETE FROM login_limits WHERE expires<=%s",(now,))
            failures = db.execute("SELECT attempts FROM login_limits WHERE client=%s",(client,)).fetchone()
            if failures and failures[0]>=12:
                return respond(429,login_form("Слишком много попыток. Попробуйте через 10 минут."))
            valid_login = hmac.compare_digest(fields.get("login",[""])[0].encode(),login.encode())
            valid_password = hmac.compare_digest(fields.get("password",[""])[0].encode(),password.encode())
            if not (valid_login and valid_password):
                db.execute("INSERT INTO login_limits VALUES(%s,1,%s) ON CONFLICT(client) DO UPDATE SET attempts=login_limits.attempts+1",(client,now+600))
                return respond(401,login_form("Неверный логин или пароль."))
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM login_limits WHERE client=%s",(client,))
            db.execute("DELETE FROM admin_sessions WHERE expires<=%s",(now,))
            db.execute("INSERT INTO admin_sessions VALUES(%s,%s)",(digest(token),now+TTL))
            return redirect("/admin/",[("Set-Cookie",f"{COOKIE}={token}; Max-Age={TTL}"+suffix)])
        if path == "/admin/logout" and method == "POST":
            db.execute("DELETE FROM admin_sessions WHERE token=%s",(digest(presented),))
            return redirect("/admin/login",[("Set-Cookie",f"{COOKIE}=; Max-Age=0"+suffix)])
        if path not in ("/admin","/admin/"):
            return respond(404)
        if method not in ("GET","HEAD"):
            return respond(405)
        if not presented or not db.execute("SELECT 1 FROM admin_sessions WHERE token=%s AND expires>%s",(digest(presented),now)).fetchone():
            return redirect("/admin/login")
        return respond(200,inbox(db,environ.get("QUERY_STRING","")))
