import base64, errno, os, shutil, struct, sys, tempfile, unittest
from unittest import mock
os.environ.update(SLSKD_URL="http://127.0.0.1:1", SLSKD_USER="u", SLSKD_PASS="p")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import app, tags
A = "L'Été & Co/Démo <b> (2020)"

def flac(path, sec=60, **t):
    c = [f"{k}={v}".encode() for k, v in t.items()]; vc = struct.pack("<I", 0) + struct.pack("<I", len(c)) + b"".join(struct.pack("<I", len(x)) + x for x in c)
    info = bytes(10) + ((44100 << 44) | (44100 * sec)).to_bytes(8, "big") + bytes(16)
    with open(path, "wb") as h: h.write(b"fLaC" + b"\0" + len(info).to_bytes(3, "big") + info + b"\x06\0\0\x05" + b"image" + b"\x84" + len(vc).to_bytes(3, "big") + vc)

class Incomplets(unittest.TestCase):
    def m(self, files, **t): return tags.missing(files, lambda r: t)
    def test_trous(self):
        self.assertIsNone(self.m(["01 - a.flac", "02 - b.flac"]))
        self.assertEqual(self.m(["01 - a.flac", "03 - b.flac"]), {"have": 2, "total": 3, "list": ["n° 2"]})
        self.assertEqual(self.m(["01-01 - a.flac", "01-02 - b.flac", "02-02 - c.flac"])["list"], ["CD 2 n° 1"])
        self.assertEqual(self.m(["CD 1/01 a.mp3", "CD 1/02 a.mp3", "CD 2/02 b.mp3"])["list"], ["CD 2 n° 1"])
        self.assertIsNone(self.m(["01-01 - a.flac", "01-02 - b.flac", "02-03 - c.flac"]))  # numérotation continue
        self.assertIsNone(self.m(["Intro.flac", "Fin.flac"]))
        self.assertIsNone(self.m(["1999.flac", "99 Luftballons.flac"][:1]))
    def test_total_des_tags(self):
        first = lambda **t: lambda r: t if r.startswith(("01 ", "01-01")) else None
        self.assertEqual(tags.missing(["01 - a.flac", "02 - b.flac"], first(tracks=4))["list"], ["n° 3", "n° 4"])
        self.assertIsNone(tags.missing(["01-01 - a.flac", "01-02 - b.flac", "02-01 - c.flac"], first(tracks=3, disc=1, discs=2)))
        self.assertEqual(tags.missing(["01 - a.flac"], first(tracks=1, discs=2))["list"], ["CD 2 entier"])
    def test_lecture(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.flac"); flac(p, 125, TRACKNUMBER="3", TRACKTOTAL="12", discnumber="1/2")
            self.assertEqual(tags.read(p), {"seconds": 125, "track": 3, "tracks": 12, "disc": 1, "discs": 2})
            fr = lambda k, v: k + (len(v) + 1).to_bytes(4, "big") + b"\0\0\0" + v
            b = fr(b"TIT2", b"x") + fr(b"TRCK", b"4/9") + bytes(20)
            with open(p, "wb") as h: h.write(b"ID3\3\0\0" + bytes([0, 0, len(b) >> 7, len(b) & 127]) + b)
            self.assertEqual(tags.read(p), {"track": 4, "tracks": 9})
            for junk in (b"", b"fLaC", b"fLaC\x84\0\0\x04\xff\xff\xff\xff", b"ID3\3\0\0\0\0\1\1TRCK", os.urandom(200)):
                with open(p, "wb") as h: h.write(junk)
                self.assertIsInstance(tags.read(p), dict)

class Partage(unittest.TestCase):
    def setUp(self):
        app.cache.clear(); self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
        app.conf.clear(); app.passed.clear(); app.CONFIG = os.path.join(self.d, "c"); os.mkdir(app.CONFIG); app.ROOTS = [os.path.realpath(self.d)]
        app.MUSIC, app.SHARE, app.MODE = os.path.join(self.d, "m"), os.path.join(self.d, "s"), "hardlink"
        os.makedirs(os.path.join(app.MUSIC, A, "CD 1")); os.mkdir(app.SHARE)
        for f in ("01.flac", "CD 1/02.flac", "cover.jpg"):
            with open(os.path.join(app.MUSIC, A, f), "w") as h: h.write(f)
    def nlink(self): return os.stat(os.path.join(app.SHARE, A, "CD 1/02.flac")).st_nlink
    def test_modes(self):
        for mode, n in (("hardlink", 2), ("copy", 1)):
            with self.subTest(mode):
                app.MODE = mode; app.share(A); self.assertEqual(self.nlink(), n)
                self.assertEqual(app.state()["library"][0]["shared"], A)
                with self.assertRaises(ValueError): app.share(A)
                app.unshare(A); self.assertEqual(os.listdir(app.SHARE), [])
                self.assertEqual(app.albums(app.MUSIC)[A]["files"], 2)
    def test_disques_differents(self):
        with mock.patch("os.link", side_effect=OSError(errno.EXDEV, "x")), self.assertRaisesRegex(ValueError, "SHARE_MODE=copy"): app.share(A)
        self.assertEqual(os.listdir(app.SHARE), [])
    def test_copie_interrompue(self):
        app.MODE = "copy"
        with mock.patch("shutil.copy2", side_effect=OSError(errno.ENOSPC, "plein")), self.assertRaises(OSError): app.share(A)
        self.assertEqual(os.listdir(app.SHARE), [])
    def test_disque_plein(self):
        app.MODE = "copy"
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1)), self.assertRaisesRegex(ValueError, "place"): app.share(A)
    def test_chemins_refuses(self):
        for p in ("..", "../m", "/etc", "", "inconnu/x"):
            for fn in (app.share, app.unshare):
                with self.assertRaises(ValueError): fn(p)
    def test_infos_et_cache(self):
        a = app.state()["library"][0]
        self.assertEqual((a["year"], a["formats"], a["files"]), (2020, ["FLAC"], 2)); self.assertGreater(a["added"], 0)
        n = os.path.join(app.MUSIC, "Autre", "1999 - Sans date fiable 12345"); os.makedirs(n)
        with open(os.path.join(n, "a.mp3"), "w") as h: h.write("x")
        self.assertEqual(len(app.state()["library"]), 1)
        lib = app.state(fresh=True)["library"]; self.assertEqual([(x["year"], x["formats"]) for x in lib], [(1999, ["MP3"]), (2020, ["FLAC"])])
        shutil.rmtree(n)
        with self.assertRaisesRegex(ValueError, "actualise"): app.share("Autre/1999 - Sans date fiable 12345")
    def test_titres(self):
        d = os.path.join(app.MUSIC, A); flac(os.path.join(d, "01.flac"), 61, TRACKNUMBER="1", TRACKTOTAL="1", DISCTOTAL="1")
        t = app.tracks(A, app.MUSIC); self.assertEqual([(x["name"], x["seconds"]) for x in t], [("01.flac", 61), ("02.flac", None)])
        for p in ("..", "../m", "x/y", ""):
            with self.assertRaises(ValueError): app.tracks(p, app.MUSIC)
    def test_config(self):
        self.assertIsNone(app.problem(app.MUSIC, app.SHARE, app.MODE))
        for k, v in (("MODE", "symlink"), ("SHARE", app.MUSIC), ("SHARE", os.path.join(app.MUSIC, A)), ("MUSIC", self.d), ("SHARE", "/inexistant")):
            with self.subTest(v), mock.patch.object(app, k, v), self.assertRaises(SystemExit): app.start()

    def test_reglages(self):
        d = os.path.realpath(self.d); new = os.path.join(d, "s2"); films = os.path.join(d, "films"); os.mkdir(films)
        with open(os.path.join(films, "f.mkv"), "w") as h: h.write("x")
        old = {"music": app.MUSIC, "share": app.SHARE, "mode": "hardlink"}
        for bad, msg in (({"share": films}, "vide"), ({"share": "/etc"}, "autorisé"), ({"share": d + "/../x"}, "autorisé"), ({"music": d}, "séparés"), ({"mode": "x"}, "SHARE_MODE"), ({"share": os.path.join(d, "non")}, "introuvable")):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, msg): app.set_paths({**old, **bad})
        self.assertEqual(app.mkdir({"path": d, "name": "s2"})["path"], new)
        for n in ("../x", "", ".x", "s2"):
            with self.assertRaises(ValueError): app.mkdir({"path": d, "name": n})
        first = app.SHARE; app.share(A)
        with mock.patch.object(app, "api", side_effect=OSError): app.set_paths({**old, "share": new, "mode": "copy"})
        app.share(A); self.assertEqual(self.nlink(), 1)
        with mock.patch.object(app, "api", side_effect=OSError): app.set_paths({**old, "share": first})  # ancien partage non vide : connu, donc accepté
        app.MUSIC = app.SHARE = "/x"; app.conf.clear(); app.start(); self.assertEqual(app.SHARE, os.path.realpath(first))
    def test_dossiers(self):
        os.symlink("/etc", os.path.join(self.d, "lien")); self.assertNotIn("lien", [x["name"] for x in app.dirs(self.d)["dirs"]])
        for p in ("/etc", os.path.join(self.d, "lien"), self.d + "/..", self.d + "x", "m"):
            with self.subTest(p), self.assertRaises(ValueError): app.dirs(p)
        self.assertEqual(app.dirs("")["dirs"][0]["path"], os.path.realpath(self.d))
    def test_nouveautes(self):
        self.assertEqual(app.sync({}), {"supported": False}); self.assertFalse(app.sync_state()["supported"])
        with mock.patch.object(app, "SYNC", app.CONFIG):
            n = app.sync({})["id"]
            with open(os.path.join(app.CONFIG, "demande")) as h: self.assertEqual(int(h.read()), n)
            self.assertEqual(app.sync_state()["request"], 0)
            with open(os.path.join(app.CONFIG, "etat.json"), "w") as h: h.write('{"running": false, "request": %d}' % n)
            self.assertEqual(app.sync_state(), {"running": False, "request": n, "supported": True})
        with mock.patch.object(app, "SYNC", "/inexistant"), self.assertRaises(ValueError): app.sync({})
    @mock.patch("time.sleep")
    def test_compte(self, _):
        h = lambda u, p: "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()
        self.assertTrue(app.allowed(h("u", "p"))); self.assertFalse(app.allowed(h("u", "x")))
        for x in (None, "", "Basic", "Basic é", "Basic !!", "Bearer x"): self.assertFalse(app.allowed(x))
        ok = {"current": "p", "user": "moi", "password": "un:long mot é"}
        for bad in ({"current": "x"}, {"user": "a:b"}, {"user": ""}, {"password": "court"}):
            with self.subTest(bad), self.assertRaises(ValueError): app.set_account({**ok, **bad})
        app.set_account(ok); self.assertFalse(app.allowed(h("u", "p"))); self.assertTrue(app.allowed(h("moi", "un:long mot é")))
        f = os.path.join(app.CONFIG, "config.json"); self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        with open(f) as x: self.assertNotIn("long mot", x.read())
if __name__ == "__main__": unittest.main()
