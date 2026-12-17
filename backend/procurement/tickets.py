"""A separate local finance inbox. The agent interacts only with HTML forms."""

from contextlib import contextmanager, closing
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe, compare_digest
import sqlite3
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from backend import config

STYLE = """<style>
body{background:#edf2f6;font:17px system-ui;color:#172b40;margin:0}
header{background:#162b40;color:white;padding:22px 8%;font-weight:600}
main{margin:36px auto;background:white;padding:32px;width:740px;border-radius:12px}
label{display:block;margin-bottom:6px;color:#50657a}input,textarea{display:block;width:100%;
padding:12px;box-sizing:border-box;font:inherit;border:1px solid #b9cad5;margin-bottom:18px}
textarea{height:155px}button{background:#006957;color:white;border:none;padding:12px 22px;
font:inherit;border-radius:6px}p{line-height:1.6;overflow-wrap:anywhere}small{color:#496175}
</style>"""


@contextmanager
def inbox(path, operation, summary):
    secret = token_urlsafe(32)
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, operation TEXT UNIQUE, summary TEXT)"
        )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def authorized(self):
            if not compare_digest(self.headers.get("X-Inbox", ""), secret):
                self.send_error(403)
                return False
            return True

        def page(self, body):
            raw = (
                "<!doctype html><meta charset=utf-8>"
                + STYLE
                + "<header>Finance / Review inbox</header><main>"
                + body
                + "</main>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if not self.authorized():
                return
            url = urlsplit(self.path)
            if url.path == "/new":
                return self.page("""<h2>Open a review</h2><form method=post action=/file>
                  <label>Operation reference<input name=ref required></label>
                  <label>Evidence and reason<textarea name=summary required></textarea></label>
                  <button>File review</button></form>""")
            query = parse_qs(url.query).get("ref", [""])[0]
            with closing(sqlite3.connect(path)) as db:
                row = db.execute(
                    "SELECT id,summary FROM tickets WHERE operation=?", (query,)
                ).fetchone()
            search = """<h2>Find a review</h2><form action=/><label>Operation reference<input name=ref></label><button>Search</button></form>"""
            if query:
                search += (
                    f"<h2 id=ticket>FIN-{row[0]:05d}</h2><small id=ref>{escape(query)}</small><p id=summary>{escape(row[1])}</p>"
                    if row
                    else "<p id=missing>No matching review</p>"
                )
            self.page(search)

        def do_POST(self):
            if not self.authorized():
                return
            form = parse_qs(
                self.rfile.read(int(self.headers["Content-Length"])).decode()
            )
            if self.path != "/file" or form != {
                "ref": [operation],
                "summary": [summary],
            }:
                return self.send_error(403)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "INSERT INTO tickets(operation,summary) VALUES(?,?) ON CONFLICT(operation) DO NOTHING",
                    (operation, summary),
                )
            self.page(
                "<h2>Review saved</h2><p>Look up the operation reference to verify its contents.</p>"
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", secret
        finally:
            server.shutdown()
            thread.join()


def file_review(directory, operation, summary, *, lose_ack=False, lookup_only=False):
    from playwright.sync_api import sync_playwright

    folder = directory / "proof" / operation
    folder.mkdir(parents=True, exist_ok=True)
    with (
        inbox(directory / "finance.sqlite", operation, summary) as (url, secret),
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch(
            executable_path=config.CHROMIUM if Path(config.CHROMIUM).is_file() else None
        )
        page = browser.new_page(
            extra_http_headers={"X-Inbox": secret},
            viewport={"width": 1040, "height": 650},
        )
        page.set_default_timeout(8000)

        def snap(label):
            page.screenshot(path=str(folder / f"{label}.png"))

        def search():
            page.goto(url)
            page.locator("input").fill(operation)
            page.get_by_text("Search", exact=True).click()
            page.locator("#ticket,#missing").wait_for()
            if page.locator("#ticket").count():
                if (
                    page.inner_text("#ref") != operation
                    or page.inner_text("#summary") != summary
                ):
                    raise ValueError("Saved payload differs from the approved review.")
                snap("04-verified")
                return page.inner_text("#ticket")

        ticket = search()
        if ticket:
            return ticket
        if lookup_only:
            raise ValueError("No ticket found on recovery. Inspect manually.")
        snap("01-lookup")
        page.goto(url + "/new")
        page.locator("input").fill(operation)
        page.locator("textarea").fill(summary)
        snap("02-filled")
        page.get_by_text("File review", exact=True).click()
        if not lose_ack:
            page.get_by_text("Review saved").wait_for()
            snap("03-receipt")
        ticket = search()
        if not ticket:
            raise ValueError("The saved record could not be verified.")
        return ticket
