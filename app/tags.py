"""Lecture minimale des tags FLAC / MP3 et détection des albums incomplets (sans dépendance)."""
import os, re, struct
DISC_DIR = re.compile(r"^(?:cd|dis[ck])[\s_-]*(\d+)", re.I)

def flac(f):
    out = {}
    while True:
        h = f.read(4)
        if len(h) < 4: return out
        kind, size = h[0] & 127, int.from_bytes(h[1:], "big")
        if kind == 0:
            b = f.read(size); v = int.from_bytes(b[10:18], "big"); rate, n = v >> 44, v & ((1 << 36) - 1)
            if rate and n: out["seconds"] = round(n / rate)
        elif kind == 4 and size < 4 << 20:
            b = f.read(size); p = 4 + struct.unpack_from("<I", b)[0]; count = struct.unpack_from("<I", b, p)[0]; p += 4
            for _ in range(count):
                n = struct.unpack_from("<I", b, p)[0]; k, _, v = b[p + 4:p + 4 + n].decode("utf-8", "replace").partition("="); p += 4 + n
                out.setdefault(k.upper(), v)
        else: f.seek(size, 1)
        if h[0] & 128: return out

def id3(f, head):
    sync = lambda b: b[0] << 21 | b[1] << 14 | b[2] << 7 | b[3]
    ver, size, out = head[3], sync(head[6:10]), {}
    if ver not in (3, 4): return out
    end = 10 + size
    while f.tell() + 10 < end:
        h = f.read(10)
        if not h[:4].strip(b"\0"): break
        n = sync(h[4:8]) if ver == 4 else int.from_bytes(h[4:8], "big")
        if h[:4] in (b"TRCK", b"TPOS") and n < 1000:
            b = f.read(n); out[{b"TRCK": "TRACKNUMBER", b"TPOS": "DISCNUMBER"}[h[:4]]] = b[1:].decode("utf-16" if b[:1] == b"\1" else "latin-1", "replace").strip("\0")
        else: f.seek(n, 1)
    return out

def read(path):
    """{track, tracks, disc, discs, seconds} ; clés absentes si inconnues."""
    try:
        with open(path, "rb") as f:
            h = f.read(4)
            if h == b"fLaC": t = flac(f)
            elif h[:3] == b"ID3": t = id3(f, h + f.read(6))
            else: return {}
    except (OSError, ValueError, IndexError, struct.error): return {}
    out = {"seconds": t["seconds"]} if "seconds" in t else {}
    for key, tot, num, alts in (("track", "tracks", "TRACKNUMBER", ("TRACKTOTAL", "TOTALTRACKS", "TRACKC")), ("disc", "discs", "DISCNUMBER", ("DISCTOTAL", "TOTALDISCS", "DISCC"))):
        a, _, b = t.get(num, "").partition("/"); b = b or next((t[x] for x in alts if x in t), "")
        if a.strip().isdigit(): out[key] = int(a)
        if b.strip().isdigit() and 0 < int(b) < 1000: out[tot] = int(b)
    return out

def number(rel):
    """(disque, piste) d'après le chemin : « 02-05 - Titre », « 05 - Titre », « CD 2/05 Titre »."""
    d, name = os.path.split(rel); m = DISC_DIR.match(os.path.basename(d)); disc = int(m[1]) if m else None
    m = re.match(r"(\d{1,2})-(\d{1,3})(?=[\s._-])", name)
    if m: return int(m[1]), int(m[2])
    m = re.match(r"(\d{1,3})(?=[\s._-])", name)
    return disc or 1, int(m[1]) if m else None

def missing(files, tags):
    """files : chemins relatifs des titres ; tags(rel) : tags déjà lus. None si rien ne semble manquer."""
    discs, total, ndiscs, bare = {}, {}, 0, 0
    for r in files:
        d, n = number(r); t = tags(r) or {}
        d, n = t.get("disc", d), t.get("track", n)
        if n is None: bare += 1
        else: discs.setdefault(d, set()).add(n)
        if "tracks" in t: total[d] = max(total.get(d, 0), t["tracks"])
        ndiscs = max(ndiscs, t.get("discs", 0))
    if not discs or bare: 
        want = max(total.values(), default=0)
        return {"have": len(files), "total": want, "list": []} if want > len(files) and ndiscs < 2 else None
    ks = sorted(discs)
    follow = len(ks) > 1 and all(min(discs[b]) > max(discs[a]) for a, b in zip(ks, ks[1:]))  # numérotation continue
    if follow: discs, total = {0: set().union(*discs.values())}, {0: max(total.values(), default=0)}
    out, want = [], 0
    count = sum(map(len, discs.values()))
    for d in sorted(discs):
        s, top = discs[d], total.get(d, 0)
        if top > 200 or (len(discs) > 1 and top >= count): top = 0  # total de tout l'album, pas du disque
        top = max(top, max(s)); want += top
        out += [(f"CD {d} n° {i}" if len(discs) > 1 else f"n° {i}") for i in range(1, top + 1) if i not in s]
    lost = [f"CD {i} entier" for i in range(1, ndiscs + 1) if i not in ks] if ndiscs <= 50 else []
    if max(ks) > 50 or (not out and not lost): return None
    return {"have": count, "total": None if lost else want, "list": out[:60] + lost}
