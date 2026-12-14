import os, json, urllib.request, http.cookiejar, traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE = "https://notrack.ai"
UA = "Mozilla/5.0 (Linux; Android 14; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
PORT = int(os.environ.get("PORT", 8000))

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def warm():
    try:
        r = urllib.request.Request(BASE + "/chat", headers={"User-Agent": UA})
        op.open(r, timeout=30).read(1024)
    except Exception as e:
        print("warm:", e)

def dispatch(payload):
    body = json.dumps(payload, ensure_ascii=False).encode()
    h = {
        "User-Agent": UA,
        "Accept": "text/event-stream, application/json",
        "Content-Type": "application/json",
        "Referer": BASE + "/chat",
        "Origin": BASE,
    }
    req = urllib.request.Request(BASE + "/api/dispatch", data=body, headers=h, method="POST")
    return op.open(req, timeout=180)

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS, GET")
    def do_GET(self):
        if self.path in ("/", "/health"):
            body = b"WORM GPT proxy OK"
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)
    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()
    def do_POST(self):
        try:
            self._handle()
        except Exception as e:
            traceback.print_exc()
            try: self.send_error(500, str(e))
            except: pass
    def _handle(self):
        if self.path != "/api/chat":
            self.send_error(404); return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            self.send_error(400, "empty"); return
        data = json.loads(raw.decode("utf-8"))
        text = data.get("text", "").strip()
        chat_id = data.get("chat_id")
        memory = data.get("memory", True)
        if not text:
            self.send_error(400, "empty text"); return
        payload = {
            "user_input": text, "mode": "usual", "model": "", "persona": "",
            "max_turns": 3, "chat_id": chat_id if memory else None,
            "attachments": [], "regenerate": False, "edit": False,
            "edit_mid": None, "via": "enter",
        }
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        def emit(obj):
            try:
                self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
            except: pass
        try:
            resp = dispatch(payload)
            buf = b""
            while True:
                chunk = resp.read(1024)
                if not chunk: break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line.startswith(b"data:"): continue
                    try:
                        ev = json.loads(line[5:].strip().decode("utf-8", "replace"))
                    except: continue
                    t = ev.get("type")
                    if t == "chat_meta" and ev.get("chat_id"):
                        emit({"type": "meta", "chat_id": ev["chat_id"]})
                    elif t == "delta":
                        emit({"type": "delta", "chunk": ev.get("chunk", "")})
                    elif t == "message":
                        emit({"type": "message", "content": ev.get("content", "")})
                    elif t == "error":
                        emit({"type": "error", "message": ev.get("message") or str(ev)})
            emit({"type": "done"})
        except Exception as e:
            emit({"type": "error", "message": str(e)})
            emit({"type": "done"})
    def log_message(self, *a): pass

if __name__ == "__main__":
    warm()
    print(f"🌐 Cloud proxy on 0.0.0.0:{PORT}")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
