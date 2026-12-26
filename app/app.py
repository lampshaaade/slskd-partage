"""Petite page web : choisir les albums partagés sur Soulseek (hardlinks) et voir les stats slskd."""
import base64, hmac, json, os, shutil, threading, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
MUSIC, SHARE = os.environ.get("MUSIC", "/data/music"), os.environ.get("SHARE", "/data/partage-soulseek")
URL, USER, PASS = os.environ["SLSKD_URL"], os.environ["SLSKD_USER"], os.environ["SLSKD_PASS"]
AUTH = "Basic " + base64.b64encode(f"{USER}:{PASS}".encode()).decode()
HTML = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"), "rb").read()
AUDIO = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aiff", ".aif", ".ape", ".wv", ".wma")
lock, token = threading.Lock(), [None]

def albums(root):
    """Albums = racine/Artiste/Album, ou racine/Dossier s'il contient directement des fichiers."""
    out = {}
    def info(files):
        st = [(f, os.stat(f)) for f in files]
        return {"files": sum(f.lower().endswith(AUDIO) for f in files), "size": sum(s.st_size for _, s in st),
                "ino": {s.st_ino for f, s in st if f.lower().endswith(AUDIO)}}
    for top in sorted(os.listdir(root), key=str.lower):
        p = os.path.join(root, top)
        if top.startswith(".") or os.path.islink(p) or not os.path.isdir(p): continue
        direct = [e.path for e in os.scandir(p) if e.is_file(follow_symlinks=False)]
        if any(f.lower().endswith(AUDIO) for f in direct): out[top] = info(direct)
        for sub in sorted(os.listdir(p), key=str.lower):
            q = os.path.join(p, sub)
            if os.path.islink(q) or not os.path.isdir(q): continue
            files = [os.path.join(r, f) for r, _, fs in os.walk(q) for f in fs if not os.path.islink(os.path.join(r, f))]
            if files: out[top + "/" + sub] = info(files)
    return out

def state():
    lib, sh = albums(MUSIC), albums(SHARE)
    by = {i: k for k, v in sh.items() for i in v["ino"]}
    row = lambda k, v: {"path": k, "files": v["files"], "size": v["size"]}
    return {"library": [{**row(k, v), "shared": next((by[i] for i in v["ino"] if i in by), k if k in sh else None)} for k, v in lib.items()],
            "shared": [row(k, v) for k, v in sh.items()]}

def api(path, method="GET", retry=True):
    if not token[0]:
        r = urllib.request.Request(URL + "/api/v0/session", json.dumps({"username": USER, "password": PASS}).encode(), {"Content-Type": "application/json"})
        token[0] = json.load(urllib.request.urlopen(r, timeout=10))["token"]
    try:
        d = urllib.request.urlopen(urllib.request.Request(URL + "/api/v0" + path, headers={"Authorization": "Bearer " + token[0]}, method=method), timeout=20).read()
        return json.loads(d) if d else None
    except urllib.error.HTTPError as e:
        if e.code == 401 and retry:
            token[0] = None; return api(path, method, False)
        raise

def rescan():
    try: api("/shares", "PUT")
    except Exception as e: print("scan slskd impossible :", e, flush=True)

def share(path):
    if path not in albums(MUSIC): raise ValueError("Album introuvable")
    src, dst = os.path.join(MUSIC, path), os.path.join(SHARE, path)
    if os.path.exists(dst): raise ValueError("Déjà partagé")
    made = []
    try:
        for r, ds, fs in os.walk(src):
            if "/" not in path: ds.clear()
            t = os.path.normpath(os.path.join(dst, os.path.relpath(r, src))); os.makedirs(t, exist_ok=True)
            for f in fs:
                if not os.path.islink(os.path.join(r, f)): os.link(os.path.join(r, f), os.path.join(t, f)); made.append(f)
    except OSError:
        shutil.rmtree(dst, ignore_errors=True); raise

def unshare(path):
    if path not in albums(SHARE): raise ValueError("Album non partagé")
    p = os.path.join(SHARE, path)
    if "/" in path:
        shutil.rmtree(p); parent = os.path.dirname(p)
        if not os.listdir(parent): os.rmdir(parent)
    else:
        for e in list(os.scandir(p)):
            if e.is_file(follow_symlinks=False): os.unlink(e.path)
        if not os.listdir(p): os.rmdir(p)

def stats():
    a, s = api("/application"), api("/telemetry/reports/transfers/summary")
    def tot(d):
        x = (s.get(d) or {}).get("Succeeded") or {}
        return {"count": x.get("count", 0), "bytes": x.get("totalBytes", 0), "users": x.get("distinctUsers", 0), "speed": x.get("averageSpeed", 0),
                "failed": sum(v.get("count", 0) for k, v in (s.get(d) or {}).items() if k != "Succeeded")}
    act = [{"user": u["username"], "file": f["filename"].replace("\\", "/").split("/")[-1], "state": f["state"], "pct": f.get("percentComplete") or 0, "speed": f.get("averageSpeed") or 0}
           for u in api("/transfers/uploads") for d in u["directories"] for f in d["files"] if "Completed" not in f["state"]]
    q = "/telemetry/reports/transfers/"
    return {"user": a["user"]["username"], "online": a["server"]["isLoggedIn"], "vpn": a.get("vpn") or {}, "shares": a["user"]["statistics"],
            "up": tot("Upload"), "down": tot("Download"), "active": act,
            "top": api(q + "leaderboard?direction=Upload") or [], "dirs": api(q + "directories?direction=Upload") or []}

class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8", extra=()):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), *extra): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def ok(self):
        if hmac.compare_digest((self.headers.get("Authorization") or "").encode(), AUTH.encode()): return True
        self.send(401, {"error": "Connexion requise"}, extra=(("WWW-Authenticate", 'Basic realm="Partage Soulseek", charset="UTF-8"'),)); return False
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/health": return self.send(200, {"ok": True})
        if not self.ok(): return
        try:
            if u.path == "/": return self.send(200, HTML, "text/html; charset=utf-8", (("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"),))
            if u.path == "/api/state": return self.send(200, state())
            if u.path == "/api/stats": return self.send(200, stats())
            if u.path == "/cover":
                q = urllib.parse.parse_qs(u.query); root = SHARE if q.get("in") == ["shared"] else MUSIC; p = q.get("path", [""])[0]
                if ".." not in p.split("/") and not p.startswith("/") and p:
                    for n in ("cover.jpg", "folder.jpg", "cover.png"):
                        f = os.path.join(root, p, n)
                        if os.path.isfile(f) and not os.path.islink(f): return self.send(200, open(f, "rb").read(), "image/png" if n.endswith("png") else "image/jpeg", (("Cache-Control", "private, max-age=86400"),))
            self.send(404, {"error": "Introuvable"})
        except Exception as e:
            print("erreur :", type(e).__name__, e, flush=True); self.send(502, {"error": "slskd ou le disque ne répond pas"})
    def do_POST(self):
        if not self.ok(): return
        if self.headers.get("X-Partage") != "1": return self.send(403, {"error": "Requête refusée"})
        try:
            path = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536)))["path"]
            fn = {"/api/share": share, "/api/unshare": unshare}[self.path]
            with lock: fn(path)
            threading.Thread(target=rescan, daemon=True).start(); self.send(200, state())
        except (KeyError, TypeError, json.JSONDecodeError): self.send(400, {"error": "Requête invalide"})
        except ValueError as e: self.send(409, {"error": str(e)})
        except OSError as e: print("erreur :", e, flush=True); self.send(500, {"error": "Erreur disque : " + (e.strerror or "inconnue")})
    def log_message(self, *a): pass

print("prêt", flush=True); ThreadingHTTPServer(("", 5031), H).serve_forever()
