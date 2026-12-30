"""Serial uploads with paths relative to a fixed FTP destination."""
from datetime import datetime, timezone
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


def matches(row, size, date):
    return (row["status"] in ("Yeni", "Yeni klasör")
            or (size and row["status"] == "Farklı")
            or (date and row.get("date_diff") is True))


def remote_time(ftp, target, facts):
    stamp = facts.get("modify")
    if not stamp:
        try:
            stamp = ftp.sendcmd("MDTM " + target)[4:].strip()
        except ftplib.error_perm:
            return None
    try:
        return datetime.strptime(stamp.split(".")[0], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def upload_paths(ftp, destination, paths, confirm, report):
    base = posixpath.normpath(destination)
    if not base.startswith("/"):
        raise ValueError("FTP hedefi mutlak bir yol olmalı.")
    listings = {}

    rows = []
    targets = set()
    planned = set()

    def scan(path, folder):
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
        if target in targets:
            raise ValueError(f"Aynı hedef iki kez seçildi: {target}")
        targets.add(target)
        if path.is_dir():
            if path.name not in names:
                planned.add(target)
                names[path.name] = {"type": "dir"}
                listings[target] = {}
            elif names[path.name].get("type") == "file":
                raise FileExistsError(target)
            report(f"Taranıyor: {target}")
            children = list(path.iterdir())
            if not children and target in listings:
                rows.append(dict(path=path, target=target, status="Yeni klasör",
                                 local_size="-", remote_size="-", directory=True))
            for child in children:
                scan(child, target)
        elif path.is_file():
            facts = names.get(path.name)
            stat = path.stat()
            size = stat.st_size
            local = datetime.fromtimestamp(stat.st_mtime, timezone.utc).replace(microsecond=0)
            modified = None
            remote = None
            status = "Yeni"
            if facts is not None:
                if facts.get("type") == "dir":
                    raise IsADirectoryError(target)
                try:
                    remote = int(facts.get("size"))
                except (ValueError, TypeError):
                    try:
                        ftp.voidcmd("TYPE I")
                        remote = ftp.size(target)
                    except ftplib.error_perm:
                        pass
                modified = remote_time(ftp, target, facts)
                status = "Bilinmiyor" if remote is None else ("Eşit boyut" if size == remote else "Farklı")
            rows.append(dict(path=path, target=target, status=status,
                             date_diff=None if modified is None else local != modified,
                             local_date=local.astimezone().strftime("%d.%m.%Y %H:%M:%S"),
                             remote_date=modified.astimezone().strftime("%d.%m.%Y %H:%M:%S") if modified else ("?" if facts is not None else "-"),
                             local_size=size,
                             remote_size=remote if remote is not None else ("-" if facts is None else "?"),
                             directory=False))
        else:
            raise FileNotFoundError(path)

    for path in dict.fromkeys(map(Path, paths)):
        scan(path, base)
    if not rows:
        return
    selected = confirm(rows)
    if selected is None:
        raise InterruptedError
    created = set()
    for row in rows:
        target = row["target"]
        if target not in selected:
            report(f"Atlandı: {target}")
            continue
        folder = target if row["directory"] else posixpath.dirname(target)
        missing = []
        while folder != base and folder not in created:
            parent = posixpath.dirname(folder)
            if folder in planned:
                missing.append(folder)
            folder = parent
        for folder in reversed(missing):
            report(f"Klasör: {folder}")
            ftp.mkd(folder)
            created.add(folder)
        if not row["directory"]:
            report(f"Yükleniyor: {target}")
            with row["path"].open("rb") as source:
                ftp.storbinary("STOR " + target, source)
            report(f"Yüklendi: {target}")
