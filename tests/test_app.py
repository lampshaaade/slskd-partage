import errno, os, shutil, struct, sys, tempfile, unittest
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
        app.check()
        for k, v in (("MODE", "symlink"), ("SHARE", app.MUSIC), ("SHARE", os.path.join(app.MUSIC, A)), ("MUSIC", self.d), ("SHARE", "/inexistant")):
            with self.subTest(v), mock.patch.object(app, k, v), self.assertRaises(SystemExit): app.check()

if __name__ == "__main__": unittest.main()
