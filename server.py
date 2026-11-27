"""PromptHost landing and first-party lead storage. Run on the intended database host."""
import argparse
import json
import mimetypes
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIRequestHandler, make_server

from site_pages import ROOT, PUBLIC, PAGES, LEGAL, render, robots, sitemap

MODE = os.getenv("PH_MODE", "local")
PORT = int(os.getenv("PORT", "8765"))
ORIGIN = os.getenv("PH_ORIGIN", f"http://127.0.0.1:{PORT}").rstrip("/")
DB = Path(os.getenv("PH_DATABASE", str(ROOT / "var" / f"{MODE}.sqlite3")))
LEGAL_DIR = os.getenv("PH_LEGAL_DIR")
CONTACT = re.compile(r"(?:[^\s@]+@[^\s@]+\.[^\s@]+|@[a-zA-Z][a-zA-Z0-9_]{4,31})")
UTM = ("utm_source","utm_medium","utm_campaign","utm_content","utm_term")
if MODE not in {"local", "live"}:
    raise ValueError("PH_MODE must be local or live")
if MODE == "live":
    if urlsplit(ORIGIN).scheme != "https" or not urlsplit(ORIGIN).hostname:
        raise ValueError("Set PH_ORIGIN to the public HTTPS origin")
    if not LEGAL_DIR or not all((Path(LEGAL_DIR)/name).is_file() for name in ["privacy.html","consent.html"]):
        raise ValueError("Set PH_LEGAL_DIR to the approved privacy and consent HTML fragments")

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
 id INTEGER PRIMARY KEY, created TEXT NOT NULL, contact TEXT NOT NULL COLLATE NOCASE UNIQUE,
 project TEXT NOT NULL, ready TEXT NOT NULL, consent_version TEXT NOT NULL, source TEXT NOT NULL,
 qualified INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS events (
 created TEXT NOT NULL, visit TEXT NOT NULL, event TEXT NOT NULL, source TEXT NOT NULL,
 UNIQUE(visit,event,source));
"""
def initialize():
    DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DB)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


def attribution(data):
    return json.dumps({key:data[key][:100] for key in UTM if isinstance(data.get(key),str) and data[key]},ensure_ascii=False,sort_keys=True)


def api(path, data):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    source = attribution(data)
    if path == "/api/leads":
        contact = data.get("contact","").strip() if isinstance(data.get("contact"),str) else ""
        project = data.get("project","").strip() if isinstance(data.get("project"),str) else ""
        errors = {}
        if len(contact)>160 or not CONTACT.fullmatch(contact):
            errors["contact"] = "Введите email или имя в Telegram с @."
        if not 5 <= len(project) <= 1200:
            errors["project"] = "Добавьте описание проекта длиной от 5 до 1200 символов."
        if errors or data.get("ready") not in ("yes","no") or data.get("consent")!="yes":
            return 422, {"fields":errors}
        with closing(sqlite3.connect(DB,timeout=5)) as db, db:
            db.execute("""INSERT INTO leads(created,contact,project,ready,consent_version,source)
                       VALUES(?,?,?,?,?,?) ON CONFLICT(contact) DO NOTHING""",
                       (now,contact.lower(),project,data["ready"],os.getenv("PH_CONSENT_VERSION","v1"),source))
    else:
        visit = data.get("visit")
        event = data.get("event")
        if event not in ("visit","cta") or not isinstance(visit,str) or not re.fullmatch(r"[a-fA-F0-9-]{36}",visit):
            return 422, {}
        with closing(sqlite3.connect(DB,timeout=5)) as db, db:
            db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,?)",(now,visit,event,source))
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
    if path in ("/api/leads","/api/events"):
        if method != "POST":
            return result(405,{})
        if environ.get("HTTP_ORIGIN") not in (None,ORIGIN):
            return result(403,{})
        if environ.get("CONTENT_TYPE","").split(";")[0] != "application/json":
            return result(415,{})
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if not 0 < length <= 16384:
                return result(413,{})
            data = json.loads(environ["wsgi.input"].read(length))
            if not isinstance(data,dict):
                return result(400,{})
            return result(*api(path,data))
        except (ValueError,UnicodeError):
            return result(400,{})
        except sqlite3.Error:
            return result(503,{"error":"storage_unavailable"})
    if method not in ("GET","HEAD"):
        return result(405,{})
    if path in PAGES or path in LEGAL:
        return send(200,render(path,ORIGIN,MODE,LEGAL_DIR),"text/html; charset=utf-8")
    if path.endswith("/index.html"):
        route = path.removesuffix("index.html")
        if route in PAGES or route in LEGAL:
            return send(200,render(route,ORIGIN,MODE,LEGAL_DIR),"text/html; charset=utf-8")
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
    with closing(sqlite3.connect(DB)) as db:
        rows = db.execute("""SELECT source,SUM(visit),SUM(cta),SUM(leads),SUM(qualified) FROM (
          SELECT source,event='visit' AS visit,event='cta' AS cta,0 AS leads,0 AS qualified FROM events WHERE created>=?
          UNION ALL SELECT source,0,0,1,qualified FROM leads WHERE created>=?
          ) GROUP BY source""",(after,after)).fetchall()
    print("Метки | Визиты | Нажали CTA | Заявки | Квалифицированные")
    for row in rows:
        print(" | ".join(map(str,row)))


class QuietLog(WSGIRequestHandler):
    def log_message(self, *args):
        pass


initialize()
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
        with closing(sqlite3.connect(DB)) as db, db:
            if args.action == "review":
                for row in db.execute("SELECT id,created,contact,project,ready,qualified FROM leads ORDER BY id DESC"):
                    print(json.dumps(row,ensure_ascii=False))
            elif not db.execute("UPDATE leads SET qualified=1 WHERE id=? AND ready='yes'",(args.id,)).rowcount:
                parser.error("Укажите ID заявки с готовым проектом")
