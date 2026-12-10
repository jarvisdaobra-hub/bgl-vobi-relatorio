"""Check read-only IMAP access at startup; expose only process health."""
import imaplib
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


def check_inbox():
    password = os.getenv("IMAP_PASSWORD")
    if not password:
        print("IMAP: waiting for mailbox credential", flush=True)
        return
    try:
        with imaplib.IMAP4_SSL(os.environ["IMAP_HOST"], 993,
                               ssl_context=ssl.create_default_context(), timeout=25) as client:
            client.login(os.environ["IMAP_USER"], password)
            status, _ = client.select("INBOX", readonly=True)
            if status != "OK":
                raise RuntimeError("select")
            status, data = client.uid("search", None, "ALL")
            if status != "OK":
                raise RuntimeError("search")
            uids = data[0].split()
            if uids:
                status, parts = client.uid("fetch", uids[-1], "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
                if status != "OK" or not any(isinstance(p, tuple) for p in parts):
                    raise RuntimeError("fetch")
                print("IMAP: read-only header check passed", flush=True)
            else:
                print("IMAP: connected; inbox is empty", flush=True)
    except Exception as exc:
        print(f"IMAP: check failed ({type(exc).__name__})", flush=True)


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path in ("/", "/health") else 404)
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    Thread(target=check_inbox, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Health).serve_forever()
