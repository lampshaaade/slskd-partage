import errno, os, shutil, sys, tempfile, unittest
from unittest import mock
os.environ.update(SLSKD_URL="http://127.0.0.1:1", SLSKD_USER="u", SLSKD_PASS="p")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import app
A = "L'Été & Co/Démo <b> (2020)"

class Partage(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.d)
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
    def test_config(self):
        app.check()
        for k, v in (("MODE", "symlink"), ("SHARE", app.MUSIC), ("SHARE", os.path.join(app.MUSIC, A)), ("MUSIC", self.d), ("SHARE", "/inexistant")):
            with self.subTest(v), mock.patch.object(app, k, v), self.assertRaises(SystemExit): app.check()

if __name__ == "__main__": unittest.main()
