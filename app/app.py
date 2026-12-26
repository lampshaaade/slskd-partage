"""Petite page web : choisir les albums partagés sur Soulseek (hardlinks ou copies) et voir les stats slskd."""
import base64, errno, hmac, json, os, re, shutil, sys, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import tags
MUSIC, SHARE = os.environ.get("MUSIC", "/data/music"), os.environ.get("SHARE", "/data/partage-soulseek")
MODE = os.environ.get("SHARE_MODE", "hardlink").strip().lower()
URL, USER, PASS = os.environ["SLSKD_URL"], os.environ["SLSKD_USER"], os.environ["SLSKD_PASS"]
AUTH = "Basic " + base64.b64encode(f"{USER}:{PASS}".encode()).decode()
HERE = os.path.dirname(os.path.abspath(__file__))
asset = lambda n: open(os.path.join(HERE, n), "rb").read()
HTML = asset("index.html")
PUBLIC = {"/manifest.webmanifest": (asset("manifest.webmanifest"), "application/manifest+json"), **{f"/icon-{n}.png": (asset(f"icon-{n}.png"), "image/png") for n in (180, 192, 512)}}
AUDIO = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aiff", ".aif", ".ape", ".wv", ".wma")
TMP = ".partage-tmp"
NO_LINK = "Hardlink impossible entre ces dossiers : utiliser un seul montage sur le même disque, ou SHARE_MODE=copy"
CACHE = 300  # secondes avant de relire la bibliothèque
lock, scan_lock, token, cache = threading.Lock(), threading.Lock(), [None], {}
known, wanted, wake = {}, set(), threading.Event()  # tags lus en arrière-plan, par fichier

def tag(path, st=None, now=False):
    """Tags d'un fichier ; s'ils ne sont pas encore connus, demande leur lecture en arrière-plan."""
    st = st or os.stat(path); k = (st.st_dev, st.st_ino, st.st_mtime_ns)
    if k not in known:
        if not now: wanted.add((k, path)); wake.set(); return None
        known[k] = tags.read(path)
    return known[k]

def reader():
    while True:
        wake.wait(); wake.clear()
        while wanted:
            k, path = wanted.pop(); known[k] = tags.read(path)

def albums(root, only=None):
    """Albums = racine/Artiste/Album, ou racine/Dossier s'il contient directement des fichiers."""
    out = {}
    def info(d, files):
        st = [(f, os.stat(f)) for f in files]
        rel = {os.path.relpath(f, d): (f, s) for f, s in st if f.lower().endswith(AUDIO)}
        first = {}  # un fichier par disque suffit pour connaître le nombre de titres
        for x in sorted(rel): first.setdefault(tags.number(x)[0], x)
        ds = os.stat(d); y = re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", os.path.basename(d))
        return {"files": sum(f.lower().endswith(AUDIO) for f in files), "added": int(getattr(ds, "st_birthtime", ds.st_mtime)), "year": int(y[-1]) if y else None,
                "names": (rel, set(first.values())), "formats": sorted({f.rsplit(".", 1)[-1].upper() for f in files if f.lower().endswith(AUDIO)}), "size": sum(s.st_size for _, s in st),
                "ino": {s.st_ino for f, s in st if f.lower().endswith(AUDIO)}}
    for top in sorted(os.listdir(root), key=str.lower):
        if only is not None and top != only.split("/")[0]: continue
        p = os.path.join(root, top)
        if top.startswith(".") or os.path.islink(p) or not os.path.isdir(p): continue
        direct = [e.path for e in os.scandir(p) if e.is_file(follow_symlinks=False)]
        if any(f.lower().endswith(AUDIO) for f in direct): out[top] = info(p, direct)
        for sub in sorted(os.listdir(p), key=str.lower):
            q = os.path.join(p, sub)
            if os.path.islink(q) or not os.path.isdir(q): continue
            files = [os.path.join(r, f) for r, _, fs in os.walk(q) for f in fs if not os.path.islink(os.path.join(r, f))]
            if files: out[top + "/" + sub] = info(q, files)
    return out

def library(fresh=False):
    """Bibliothèque en cache : la relire entièrement peut être long."""
    with scan_lock:
        if fresh or cache.get("root") != MUSIC or time.monotonic() - cache["at"] > CACHE:
            cache.update(root=MUSIC, data=albums(MUSIC), at=time.monotonic())
        return cache["data"]

def gaps(v):
    rel, first = v["names"]
    return tags.missing(list(rel), lambda x: tag(*rel[x]) if x in first else None)

def tracks(path, root):
    v = albums(root, path).get(path)
    if not v: raise ValueError("Album introuvable, actualise la liste")
    out = []
    for x, (f, s) in v["names"][0].items():
        t = tag(f, s, now=True); d, n = tags.number(x)
        out.append((t.get("disc", d), t.get("track", n) or 999, {"name": os.path.basename(x), "disc": t.get("disc", d), "size": s.st_size, "seconds": t.get("seconds")}))
    return [x[2] for x in sorted(out, key=lambda x: (x[0], x[1], x[2]["name"]))]

def state(fresh=False):
    lib, sh = library(fresh), albums(SHARE)
    by = {i: k for k, v in sh.items() for i in v["ino"]}
    row = lambda k, v: {"path": k, **{x: v[x] for x in ("files", "size", "added", "year", "formats")}, "missing": gaps(v)}
    out = {"mode": MODE, "library": [{**row(k, v), "shared": next((by[i] for i in v["ino"] if i in by), k if k in sh else None)} for k, v in lib.items()],
            "shared": [row(k, v) for k, v in sh.items()]}
    out["checking"] = bool(wanted)
    return out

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
    src, dst = os.path.join(MUSIC, path), os.path.join(SHARE, path)
    if path not in library() or not os.path.isdir(src): raise ValueError("Album introuvable, actualise la liste")
    if os.path.exists(dst): raise ValueError("Déjà partagé")
    files = []
    for r, ds, fs in os.walk(src):
        if "/" not in path: ds.clear()
        files += [os.path.join(r, f) for f in fs if not os.path.islink(os.path.join(r, f))]
    if MODE == "copy" and sum(os.path.getsize(f) for f in files) > shutil.disk_usage(SHARE).free:
        raise ValueError("Pas assez de place pour copier cet album")
    # Préparé à part puis renommé : un échec ne laisse jamais d'album incomplet dans le partage
    tmp = os.path.join(SHARE, TMP); shutil.rmtree(tmp, ignore_errors=True)
    try:
        for f in files:
            t = os.path.join(tmp, os.path.relpath(f, src)); os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.copy2(f, t) if MODE == "copy" else os.link(f, t)
        os.makedirs(os.path.dirname(dst), exist_ok=True); os.rename(tmp, dst)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if MODE == "hardlink" and e.errno in (errno.EXDEV, errno.EPERM, errno.ENOTSUP): raise ValueError(NO_LINK)
        raise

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
    return {"mode": MODE, "user": a["user"]["username"], "online": a["server"]["isLoggedIn"], "vpn": a.get("vpn") or {}, "shares": a["user"]["statistics"],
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
        if u.path in PUBLIC: return self.send(200, *PUBLIC[u.path], (("Cache-Control", "max-age=86400"),))
        if not self.ok(): return
        try:
            if u.path == "/api/tracks":
                q = urllib.parse.parse_qs(u.query)
                return self.send(200, tracks(q.get("path", [""])[0], SHARE if q.get("in") == ["shared"] else MUSIC))
            if u.path == "/": return self.send(200, HTML, "text/html; charset=utf-8", (("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"),))
            if u.path == "/api/state": return self.send(200, state("refresh" in urllib.parse.parse_qs(u.query, keep_blank_values=True)))
            if u.path == "/api/stats": return self.send(200, stats())
            if u.path == "/cover":
                q = urllib.parse.parse_qs(u.query); root = SHARE if q.get("in") == ["shared"] else MUSIC; p = q.get("path", [""])[0]
                if ".." not in p.split("/") and not p.startswith("/") and p:
                    for n in ("cover.jpg", "folder.jpg", "cover.png"):
                        f = os.path.join(root, p, n)
                        if os.path.isfile(f) and not os.path.islink(f): return self.send(200, open(f, "rb").read(), "image/png" if n.endswith("png") else "image/jpeg", (("Cache-Control", "private, max-age=86400"),))
            self.send(404, {"error": "Introuvable"})
        except ValueError as e: self.send(404, {"error": str(e)})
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

def check():
    """Refuse une configuration dangereuse, signale des hardlinks impossibles."""
    if MODE not in ("hardlink", "copy"): sys.exit(f"SHARE_MODE doit valoir hardlink ou copy, pas « {MODE} »")
    for name, d in (("MUSIC", MUSIC), ("SHARE", SHARE)):
        if not os.path.isdir(d): sys.exit(f"{name} : dossier introuvable ({d})")
    m, s = os.path.realpath(MUSIC), os.path.realpath(SHARE)
    if os.path.commonpath([m, s]) in (m, s): sys.exit("MUSIC et SHARE doivent être deux dossiers séparés, aucun dans l'autre")
    if not os.access(SHARE, os.W_OK): sys.exit(f"SHARE : écriture impossible ({SHARE})")
    if MODE == "hardlink":
        f = next((os.path.join(r, f) for r, _, fs in os.walk(MUSIC) for f in fs if not os.path.islink(os.path.join(r, f))), None)
        if f:
            t = os.path.join(SHARE, TMP + "-test")
            try: os.link(f, t); os.unlink(t)
            except OSError as e: print("attention :", NO_LINK, f"({e.strerror})", flush=True)

if __name__ == "__main__":
    check(); print(f"prêt (mode {MODE})", flush=True)
    threading.Thread(target=reader, daemon=True).start()
    ThreadingHTTPServer(("", 5031), H).serve_forever()
