import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import ftp_client as app
import updater as u


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Örnek FTP ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "ftp_connections.db"
        self.exe = self.folder / "My App.exe"
        self.exe.write_bytes(b"old")

    def test_database(self):
        with patch.object(app, "DB_PATH", self.db):
            client = app.FTPClient.__new__(app.FTPClient)
            client.conn_combo = MagicMock()
            client.init_db()
            self.assertTrue(self.db.is_file())
            db = sqlite3.connect(self.db)
            db.execute("INSERT INTO ftp_connections(name) VALUES ('sample')")
            db.commit()
            db.close()
            before = self.db.read_bytes()
            client.init_db()
            client.load_connections()
            client.conn_combo.__setitem__.assert_called_with("values", ["sample"])
            self.assertEqual(self.db.read_bytes(), before)

    def test_release(self):
        url = f"https://github.com/{u.REPO}/releases/download/v1.0.19/{u.ASSET}"
        asset = dict(name=u.ASSET, browser_download_url=url, digest="sha256:"+"a"*64)
        data = dict(tag_name="v1.0.19", assets=[dict(name="icon.png"), asset])
        with patch.object(u, "urlopen", side_effect=lambda *a, **k: io.BytesIO(json.dumps(data).encode())):
            self.assertEqual(u.latest("1.0.18"), ("1.0.19", url, "a"*64))
            self.assertIsNone(u.latest("1.0.19"))
            self.assertIsNone(u.latest("1.0.20"))
            asset["browser_download_url"] = "https://example.invalid/"
            with self.assertRaises(ValueError):
                u.latest("1.0.17")

    def test_bad_download(self):
        with patch.object(u, "urlopen", return_value=io.BytesIO(b"broken")), patch.object(u, "launch") as run:
            with self.assertRaises(ValueError):
                u.download(self.exe, "mock", "a"*64)
            run.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [self.exe])

    def test_rollback(self):
        stage = self.folder / "stage"
        stage.mkdir()
        helper = stage / self.exe.name
        helper.write_bytes(b"new")
        (self.folder / u.ICONS[0]).write_bytes(b"old icon")
        with patch.object(u, "launch", side_effect=OSError):
            with self.assertRaises(OSError):
                u.install(helper, Path(__file__).parent)
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertEqual((self.folder / u.ICONS[0]).read_bytes(), b"old icon")
        self.assertFalse((self.folder / u.ICONS[1]).exists())

    def test_package(self):
        from PyInstaller.archive.readers import CArchiveReader
        path = Path("dist/v1.0.19") / u.ASSET
        archive = CArchiveReader(str(path))
        for name in u.ICONS:
            self.assertEqual(archive.extract(name), Path(name).read_bytes())
        self.assertFalse(any(n.lower().endswith((".db", ".sqlite", ".sqlite3", ".log", ".env", ".pem", ".key")) for n in archive.toc))
        self.assertIn(b"1.0.19", archive.extract("ftp_client"))

    def test_windows_icon_resources(self):
        import struct
        import pefile
        from PIL import Image

        sizes = {16, 20, 24, 28, 32, 36, 40, 44, 48, 56, 60, 64, 72, 80, 96, 128, 256}
        for name in ("icon.ico", "owl_icon.ico"):
            with Image.open(name) as image:
                self.assertEqual(image.ico.sizes(), {(n, n) for n in sizes})
                for n in sizes:
                    frame = image.ico.getimage((n, n))
                    self.assertEqual(frame.size, (n, n))
                    self.assertEqual(frame.getchannel("A").getextrema(), (0, 255))
        with pefile.PE(str(Path("dist/v1.0.19") / u.ASSET), fast_load=True) as pe:
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            group = next(e for e in pe.DIRECTORY_ENTRY_RESOURCE.entries if e.id == 14)
            data = group.directory.entries[0].directory.entries[0].data.struct
            raw = pe.get_data(data.OffsetToData, data.Size)
            self.assertEqual(struct.unpack_from("<HHH", raw), (0, 1, len(sizes)))
            self.assertEqual({raw[i] or 256 for i in range(6, len(raw), 14)}, sizes)

    def test_bundled_drag_and_drop(self):
        from PyInstaller.archive.readers import CArchiveReader
        archive = CArchiveReader(str(Path("dist/v1.0.19") / u.ASSET))
        modules = archive.open_embedded_archive("PYZ.pyz").toc
        for module in ("tkinterdnd2", "tkinterdnd2.TkinterDnD", "transfers"):
            self.assertIn(module, modules)
        names = [n.replace(chr(92), "/").lower() for n in archive.toc]
        for pattern in ("python3", "_tkinter", "tcl", "tkinterdnd2/tkdnd/win-x64"):
            self.assertTrue(any(n.startswith(pattern) and n.endswith((".dll", ".pyd")) for n in names), pattern)
        self.assertTrue(any(n.endswith("/pkgindex.tcl") and "tkdnd" in n for n in names))
