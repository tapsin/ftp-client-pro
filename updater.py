import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

REPO = "tapsin/ftp-client-pro"
ASSET = "ftp_client.exe"
ICONS = ("owl_icon.ico", "icon.ico", "icon.png", "ilrehberim-icon.png",
         "ilrehberim-icon250x250.png")


def latest(current):
    with urlopen(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=10) as response:
        data = json.load(response)
    tag = data["tag_name"]
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        return
    version = tag.lstrip("v")
    if tuple(map(int, version.split("."))) <= tuple(map(int, current.split("."))):
        return
    for asset in data["assets"]:
        name = asset["name"]
        if name.lower() == ASSET:
            url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
            digest = asset.get("digest") or ""
            if (asset["browser_download_url"] == url and
                    re.fullmatch("sha256:[a-f0-9]{64}", digest)):
                return version, url, digest[7:]
    raise ValueError("Güvenilir güncelleme dosyası bulunamadı.")


def launch(exe, **extra):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    env.update(extra)
    return subprocess.Popen([str(exe)], cwd=exe.parent, env=env)


def download(exe, url, digest):
    stage = Path(tempfile.mkdtemp(prefix=".ftp-update-", dir=exe.parent))
    helper = stage / exe.name
    try:
        with urlopen(url, timeout=60) as response, helper.open("xb") as out:
            shutil.copyfileobj(response, out)
        with helper.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("SHA-256 doğrulaması başarısız.")
        launch(helper, FTP_INSTALL_PID=str(os.getpid()))
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def retry(operation):
    for _ in range(120):
        try:
            return operation()
        except PermissionError:
            time.sleep(.25)
    return operation()


def install(helper, resources):
    stage = helper.parent
    target = stage.parent / helper.name
    backup = stage / "backup"
    backup.mkdir()
    changed = []
    try:
        # Windows locks the running EXE until both PyInstaller processes exit.
        for dest in [target, *(target.parent / name for name in ICONS)]:
            source = helper if dest == target else resources / dest.name
            temp = stage / "incoming"
            shutil.copyfile(source, temp)
            old = backup / dest.name
            if dest.exists():
                shutil.copyfile(dest, old)
            retry(lambda: temp.replace(dest))
            changed.append((dest, old))
        launch(target, FTP_CLEAN_STAGE=stage.name)
    except Exception:
        for dest, old in reversed(changed):
            if old.exists():
                old.replace(dest)
            else:
                dest.unlink(missing_ok=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def startup():
    exe = Path(sys.executable)
    parent = os.environ.pop("FTP_INSTALL_PID", None)
    if parent and re.fullmatch(r"\.ftp-update-[a-z0-9_]{8}", exe.parent.name):
        import _winapi
        from tkinter import messagebox
        try:
            try:
                handle = _winapi.OpenProcess(0x100000, False, int(parent))
            except OSError as exc:
                if exc.winerror != 87:
                    raise
            else:
                try:
                    if _winapi.WaitForSingleObject(handle, 60000):
                        raise TimeoutError("Uygulama kapanmadı.")
                finally:
                    _winapi.CloseHandle(handle)
            install(exe, Path(__file__).parent)
        except Exception as exc:
            messagebox.showerror("Güncelleme başarısız", str(exc))
        return True
    name = os.environ.pop("FTP_CLEAN_STAGE", "")
    if re.fullmatch(r"\.ftp-update-[a-z0-9_]{8}", name):
        stage = exe.parent / name
        try:
            retry(lambda: (stage / exe.name).unlink(missing_ok=True))
            stage.rmdir()
        except OSError:
            pass
    return False

def sync_icons(folder, resources):
    for name in ICONS:
        dest = folder / name
        source = resources / name
        try:
            if dest.is_file() and dest.read_bytes() == source.read_bytes():
                continue
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
                temp = Path(out.name)
                out.write(source.read_bytes())
            try:
                temp.replace(dest)
            finally:
                temp.unlink(missing_ok=True)
        except OSError:
            # Embedded images remain available in read-only installations.
            continue
