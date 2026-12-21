"""Serial uploads with paths relative to a fixed FTP destination."""
import ftplib
import posixpath
from pathlib import Path


def remote_names(ftp, folder):
    try:
        return {name: facts for name, facts in ftp.mlsd(folder)}
    except ftplib.error_perm as error:
        if not str(error).startswith(("500", "501", "502", "504")):
            raise
        return {posixpath.basename(name.rstrip("/")): {} for name in ftp.nlst(folder)}


def upload_paths(ftp, destination, paths, confirm, report):
    base = posixpath.normpath(destination)
    if not base.startswith("/"):
        raise ValueError("FTP hedefi mutlak bir yol olmalı.")
    listings = {}

    def send(path, folder):
        if not path.name or path.name in (".", "..") or any(c in path.name for c in "\r\n"):
            raise ValueError("Geçersiz dosya adı")
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            report(f"Bağlantı atlandı: {path.name}")
            return
        if path.name.casefold().startswith("ftp_connections.db"):
            report("Bağlantı veritabanı atlandı.")
            return
        if folder not in listings:
            listings[folder] = remote_names(ftp, folder)
        names = listings[folder]
        target = posixpath.join(folder, path.name)
        if path.is_dir():
            if path.name not in names:
                ftp.mkd(target)
                names[path.name] = {"type": "dir"}
                listings[target] = {}
            elif names[path.name].get("type") == "file":
                raise FileExistsError(target)
            report(f"Klasör: {target}")
            for child in path.iterdir():
                send(child, target)
        elif path.is_file():
            if path.name in names:
                facts = names[path.name]
                if facts.get("type") == "dir":
                    raise IsADirectoryError(target)
                if not confirm(path, target, facts):
                    report(f"Atlandı: {target}")
                    return
            with path.open("rb") as source:
                ftp.storbinary("STOR " + target, source)
            names[path.name] = {"type": "file"}
            report(f"Yüklendi: {target}")
        else:
            raise FileNotFoundError(path)

    for path in dict.fromkeys(map(Path, paths)):
        send(path, base)
