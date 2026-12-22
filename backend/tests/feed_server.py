"""A real web server that plays the part of a news site."""

import http.server
import threading
from email.utils import format_datetime


class Site:
    def __init__(self):
        self.items: list[str] = []
        self.status = 200
        self.requests: list[dict] = []
        self.body: bytes | None = None
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                site.requests.append({"path": self.path, **dict(self.headers)})
                body = site.body if site.body is not None else site.feed()
                tag = f'"{hash(body)}"'
                if site.status == 200 and self.headers.get("If-None-Match") == tag:
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(site.status)
                self.send_header("ETag", tag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self._httpd.server_port}/rss"

    def add(self, title, at, guid=None, link="https://paper.test/a"):
        self.items.insert(
            0,
            f"<item><title>{title}</title><link>{link}</link><guid>{guid or title}</guid>"
            f"<pubDate>{format_datetime(at)}</pubDate></item>",
        )

    def feed(self) -> bytes:
        return f'<rss version="2.0"><channel><title>x</title>{"".join(self.items)}</channel></rss>'.encode()

    def close(self):
        self._httpd.shutdown()
