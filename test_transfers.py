"""Loopback-only FTP fixture. All data stays in memory."""
import ftplib
import posixpath
import socket
import socketserver
import tempfile
import threading
import unittest
from pathlib import Path

from transfers import upload_paths


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        def reply(s):
            self.wfile.write((s + "\r\n").encode())
        files, dirs = self.server.files, self.server.dirs
        reply("220 fixture")
        cwd = "/"
        while True:
            try:
                line = self.rfile.readline()
            except ConnectionResetError:
                return
            if not line:
                return
            cmd, _, arg = line.decode().rstrip("\r\n").partition(" ")
            target = posixpath.normpath(posixpath.join(cwd, arg))
            if cmd == "USER":
                reply("331 password")
            elif cmd == "PASS":
                self.server.connected.set()
                reply("230 test")
            elif cmd == "PWD":
                reply(f'257 "{cwd}"')
            elif cmd == "CWD" and target in dirs:
                cwd = target
                reply("250 OK")
            elif cmd == "TYPE":
                reply("200 OK")
            elif cmd == "PASV":
                listener = socket.create_server(("127.0.0.1", 0))
                listener.settimeout(8)
                hi, lo = divmod(listener.getsockname()[1], 256)
                reply(f"227 Passive (127,0,0,1,{hi},{lo})")
            elif cmd == "MKD" and posixpath.dirname(target) in dirs and target not in dirs:
                dirs.add(target)
                reply(f'257 "{target}"')
            elif cmd in ("LIST", "MLSD", "NLST", "STOR"):
                with listener, listener.accept()[0] as data:
                    data.settimeout(8)
                    if cmd == "STOR" and posixpath.dirname(target) not in dirs:
                        reply("550 missing parent")
                        continue
                    reply("150 start")
                    if cmd == "STOR":
                        with data.makefile("rb") as source:
                            files[target] = source.read()
                    else:
                        for item in sorted(dirs | files.keys()):
                            if item == "/" or posixpath.dirname(item) != (cwd if arg == "-a" else target):
                                continue
                            name = posixpath.basename(item)
                            kind = "dir" if item in dirs else "file"
                            if cmd == "MLSD":
                                name = f"type={kind}; {name}"
                            if cmd == "LIST":
                                name = ("d" if item in dirs else "-") + "rwxr-xr-x 1 test test 8 Jan 01 12:00 " + name
                            data.sendall((name + "\r\n").encode())
                reply("226 OK")
            elif cmd == "QUIT":
                reply("221 bye")
                return
            else:
                reply("502 unsupported")


class LocalFTP(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __exit__(self, *args):
        self.shutdown()
        self.server_close()

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.connected = threading.Event()
        self.files = {}
        self.dirs = {"/", "/target"}
        threading.Thread(target=self.serve_forever, daemon=True).start()


def sample(folder, prefix):
    folder.mkdir(parents=True)
    root = folder / (prefix + " Klasör")
    sub = root / "alt {test}" / "İç"
    (sub / "boş").mkdir(parents=True)
    (root / "ilk.txt").write_bytes(b"test")
    (sub / "veri.bin").write_bytes(bytes(range(256)) * 100)
    (sub / "sıfır").touch()
    (folder / (prefix + ".txt")).write_bytes(prefix.encode())
    return sorted(folder.iterdir())


class TestUploads(unittest.TestCase):
    def test_tree_and_conflict(self):
        with LocalFTP() as server, tempfile.TemporaryDirectory() as d, ftplib.FTP(timeout=5) as ftp:
            ftp.connect(*server.server_address)
            ftp.login("test", "test")
            paths = sample(Path(d) / "local", "Örnek")
            (paths[0] / "ftp_connections.db").write_bytes(b"synthetic")
            server.files["/target/Örnek.txt"] = b"keep"
            upload_paths(ftp, "/target", paths, lambda *_: False, lambda _: None)
            self.assertEqual(server.files["/target/Örnek.txt"], b"keep")
            upload_paths(ftp, "/target", paths, lambda *_: True, lambda _: None)
            self.assertEqual(server.files["/target/Örnek.txt"], "Örnek".encode())
            self.assertEqual(server.files["/target/Örnek Klasör/alt {test}/İç/veri.bin"], bytes(range(256))*100)
            self.assertIn("/target/Örnek Klasör/alt {test}/İç/boş", server.dirs)
            self.assertEqual(len(server.files), 4)
            self.assertEqual(ftp.pwd(), "/")
