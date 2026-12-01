"""PromptHost landing and first-party lead storage. Run on the intended database host."""
import argparse
import json
import mimetypes
import os
import re
import psycopg
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import WSGIRequestHandler, make_server

from site_pages import PUBLIC, PAGES, LEGAL, render, robots, sitemap
import admin
from survey import normalize_phone, validate
from storage import connect, launch_deadline

MODE = os.getenv("PH_MODE", "local")
PORT = int(os.getenv("PORT", "8765"))
ORIGIN = os.getenv("PH_ORIGIN", f"http://127.0.0.1:{PORT}").rstrip("/")
POST_ORIGINS = {None, ORIGIN}
origin_url = urlsplit(ORIGIN)
if MODE == "local" and origin_url.hostname in {"127.0.0.1", "localhost"}:
    port_suffix = f":{origin_url.port}" if origin_url.port else ""
    POST_ORIGINS.update(f"{origin_url.scheme}://{host}{port_suffix}" for host in ("127.0.0.1", "localhost"))
LEGAL_DIR = os.getenv("PH_LEGAL_DIR")
CONTACT = re.compile(r"(?:[^\s@]+@[^\s@]+\.[^\s@]+|@[a-zA-Z][a-zA-Z0-9_]{4,31})")
UTM = ("utm_source","utm_medium","utm_campaign","utm_content","utm_term")
if MODE not in {"local", "live"}:
    raise ValueError("PH_MODE must be local or live")
if MODE == "live":
    if urlsplit(ORIGIN).scheme != "https" or not urlsplit(ORIGIN).hostname:
        raise ValueError("Set PH_ORIGIN to the public HTTPS origin")
    if LEGAL_DIR:
        if not all((Path(LEGAL_DIR)/name).is_file() for name in ["privacy.html","consent.html"]):
            raise ValueError("PH_LEGAL_DIR must contain privacy.html and consent.html")
    elif not os.getenv("PH_OPERATOR") or not os.getenv("PH_PRIVACY_EMAIL"):
        raise ValueError("Set PH_OPERATOR and PH_PRIVACY_EMAIL or mount your approved PH_LEGAL_DIR")

def attribution(data):
    return json.dumps({key:data[key][:100] for key in UTM if isinstance(data.get(key),str) and data[key]},ensure_ascii=False,sort_keys=True)


def api(path, data):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    source = attribution(data)
    if path == "/api/leads":
        contact = data.get("contact","").strip() if isinstance(data.get("contact"),str) else ""
        phone = normalize_phone(data.get("phone", ""))
        errors = validate(data)
        if phone is None:
            errors["phone"] = "Проверьте номер. Например, +7 999 123-45-67."
        if contact and (len(contact)>160 or not CONTACT.fullmatch(contact)):
            errors["contact"] = "Введите email или имя в Telegram с @."
        elif not contact and phone == "":
            errors["contact"] = "Оставьте email, имя в Telegram или номер телефона."
        if errors or data.get("consent")!="yes":
            return 422, {"fields":errors}
        profile = {"types":list(dict.fromkeys(data["types"])), "first":data["first"], "role":data["role"]}
        with connect() as db:
            db.execute("""INSERT INTO leads(created,contact,phone,project,ready,consent_version,source,profile)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(lower(contact)) DO NOTHING""",
                       (now,contact.lower() or phone,phone or None,"",data["ready"],
                        os.getenv("PH_CONSENT_VERSION","v3"),source,json.dumps(profile)))
    else:
        visit = data.get("visit")
        event = data.get("event")
        if event not in ("visit","cta") or not isinstance(visit,str) or not re.fullmatch(r"[a-fA-F0-9-]{36}",visit):
            return 422, {}
        with connect() as db:
            db.execute("INSERT INTO events VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(now,visit,event,source))
    return 200, {"ok":True}


def application(environ,start_response):
    path = environ.get("PATH_INFO","/")
    method = environ["REQUEST_METHOD"]
    def send(code, content, mime, extra=()):
        raw = content.encode("utf-8") if isinstance(content,str) else content
        start_response(f"{code} {HTTPStatus(code).phrase}",[("Content-Type",mime),("Content-Length",str(len(raw))),
                       ("X-Content-Type-Options","nosniff"),("Referrer-Policy","strict-origin-when-cross-origin"),*extra])
        return [] if method=="HEAD" else [raw]
    def result(code, data):
        return send(code,json.dumps(data,ensure_ascii=False),"application/json; charset=utf-8",[("Cache-Control","no-store")])
    if path == "/health":
        try:
            with connect() as db:
                db.execute("SELECT 1")
        except psycopg.Error:
            return result(503,{"ok":False})
        return result(200,{"ok":True})
    if path == "/admin" or path.startswith("/admin/"):
        return admin.handle(path,environ,send,ORIGIN,POST_ORIGINS)
    if path in ("/api/leads","/api/events"):
        if method != "POST":
            return result(405,{})
        if environ.get("HTTP_ORIGIN") not in POST_ORIGINS:
            return result(403,{})
        native_form = path == "/api/leads" and environ.get("CONTENT_TYPE","").split(";")[0] == "application/x-www-form-urlencoded"
        if not native_form and environ.get("CONTENT_TYPE","").split(";")[0] != "application/json":
            return result(415,{})
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if not 0 < length <= 16384:
                return result(413,{})
            body = environ["wsgi.input"].read(length)
            if native_form:
                fields = parse_qs(body.decode(),max_num_fields=32)
                data = {k:(values if k=="types" else values[-1]) for k,values in fields.items()}
            else:
                data = json.loads(body)
            if not isinstance(data,dict):
                return result(400,{})
            code, response = api(path,data)
            if native_form:
                message = "Заявка принята" if code==200 else "Проверьте контакт и ответы"
                return send(code,admin.page(message,'<p><a href="/#early">Вернуться на главную</a></p>'),"text/html; charset=utf-8",[("Cache-Control","no-store")])
            return result(code,response)
        except (ValueError,UnicodeError):
            return result(400,{})
        except psycopg.Error:
            return result(503,{"error":"storage_unavailable"})
    if method not in ("GET","HEAD"):
        return result(405,{})
    if path in PAGES or path in LEGAL:
        return send(200,render(path,ORIGIN,MODE,LEGAL_DIR,DEADLINE),"text/html; charset=utf-8",[("Cache-Control","no-cache")])
    if path.endswith("/index.html"):
        route = path.removesuffix("index.html")
        if route in PAGES or route in LEGAL:
            return send(200,render(route,ORIGIN,MODE,LEGAL_DIR,DEADLINE),"text/html; charset=utf-8",[("Cache-Control","no-cache")])
    if path+"/" in PAGES+list(LEGAL):
        query = environ.get("QUERY_STRING","")
        return send(308,b"","text/plain",[("Location",path+"/"+("?"+query if query else ""))])
    if path in ("/robots.txt","/sitemap.xml"):
        if path=="/robots.txt":
            return send(200,robots(ORIGIN,MODE),"text/plain; charset=utf-8")
        return send(200,sitemap(ORIGIN),"application/xml; charset=utf-8")
    if re.fullmatch(r"/assets/[a-zA-Z0-9_.-]+",path):
        file = PUBLIC / path.lstrip("/")
        if file.is_file():
            return send(200,file.read_bytes(),mimetypes.guess_type(file.name)[0] or "application/octet-stream")
    return send(404,'<!doctype html><html lang="ru"><meta charset="utf-8"><title>Страница не найдена — PromptHost</title><main><h1>Страница не найдена</h1><a href="/">На главную PromptHost</a></main></html>',"text/html; charset=utf-8")


def report(days):
    after = (datetime.now(timezone.utc)-timedelta(days=days)).isoformat(timespec="seconds")
    with connect() as db:
        rows = db.execute("""SELECT source,SUM(visit),SUM(cta),SUM(leads),SUM(qualified) FROM (
          SELECT source,(event='visit')::int AS visit,(event='cta')::int AS cta,0 AS leads,0 AS qualified FROM events WHERE created>=%s
          UNION ALL SELECT source,0,0,1,qualified FROM leads WHERE created>=%s
          ) AS activity GROUP BY source""",(after,after)).fetchall()
    print("Метки | Визиты | Нажали CTA | Заявки | Квалифицированные")
    for row in rows:
        print(" | ".join(map(str,row)))


class QuietLog(WSGIRequestHandler):
    def log_message(self, *args):
        pass


DEADLINE = launch_deadline()
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["serve","report","review","qualify"],nargs="?",default="serve")
    parser.add_argument("--days",type=int,default=7)
    parser.add_argument("--id",type=int)
    args = parser.parse_args()
    if args.action == "serve":
        print(f"PromptHost: {ORIGIN} ({MODE})",flush=True)
        with make_server("127.0.0.1",PORT,application,handler_class=QuietLog) as server:
            server.serve_forever()
    elif args.action == "report":
        report(args.days)
    else:
        with connect() as db:
            if args.action == "review":
                for row in db.execute("SELECT id,created,contact,project,ready,qualified,phone FROM leads ORDER BY id DESC"):
                    print(json.dumps(row,ensure_ascii=False,default=str))
            elif not db.execute("UPDATE leads SET qualified=1 WHERE id=%s AND ready='yes'",(args.id,)).rowcount:
                parser.error("Укажите ID заявки с готовым проектом")
