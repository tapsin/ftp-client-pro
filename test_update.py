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
        url = f"https://github.com/{u.REPO}/releases/download/v1.0.18/{u.ASSET}"
        asset = dict(name=u.ASSET, browser_download_url=url, digest="sha256:"+"a"*64)
        data = dict(tag_name="v1.0.18", assets=[dict(name="icon.png"), asset])
        with patch.object(u, "urlopen", side_effect=lambda *a, **k: io.BytesIO(json.dumps(data).encode())):
            self.assertEqual(u.latest("1.0.9"), ("1.0.18", url, "a"*64))
            self.assertIsNone(u.latest("1.0.18"))
            self.assertIsNone(u.latest("1.0.19"))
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
        path = Path("dist/v1.0.18") / u.ASSET
        archive = CArchiveReader(str(path))
        for name in u.ICONS:
            self.assertEqual(archive.extract(name), Path(name).read_bytes())
        self.assertFalse(any(n.lower().endswith((".db", ".sqlite", ".sqlite3", ".log", ".env", ".pem", ".key")) for n in archive.toc))
        self.assertIn(b"1.0.18", archive.extract("ftp_client"))
