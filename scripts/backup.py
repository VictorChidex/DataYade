"""Back up or restore DataYade's own data: the database plus the media library, uploaded fonts and recordings.

Models, tools, downloads and caches are left out (they can be fetched or rebuilt). .env is left out too, because it
holds passwords; keep your own copy of it somewhere safe.

    apps/api/.venv/Scripts/python -I scripts/backup.py backup [folder]       -> backups/dataYade-YYYYMMDD-HHMMSS.zip
    apps/api/.venv/Scripts/python -I scripts/backup.py restore <zip> [data folder]

The backup is safe while DataYade is running (the database is copied with SQLite's online backup). Restore refuses to
run while the API is up, and never deletes anything: the current database and folders are moved into
data/before-restore-<time>/ first. Standard library only; it does not import the app."""
import datetime as dt, json, shutil, socket, sqlite3, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FOLDERS = ["media", "fonts", "recordings"]   # the user's own files; everything else in data/ can be re-created
DB = "dataYade.db"
STORED = {".mp4", ".mov", ".webm", ".mkv", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".woff2", ".zip"}


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"


def backup(out_dir: Path, data: Path = DATA) -> Path:
    db = data / DB
    if not db.exists():
        sys.exit(f"No database at {db}: nothing to back up.")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"dataYade-{stamp}.zip"
    files = 0
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / DB
        src, dst = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True), sqlite3.connect(copy)
        with dst:
            src.backup(dst)                      # a consistent snapshot, even while the API is writing
        src.close(); dst.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(copy, DB); files += 1
            for name in FOLDERS:
                folder = data / name
                if not folder.is_dir():
                    continue
                for f in sorted(folder.rglob("*")):
                    if f.is_file():
                        kind = zipfile.ZIP_STORED if f.suffix.lower() in STORED else zipfile.ZIP_DEFLATED   # media is already compressed
                        z.write(f, f.relative_to(data).as_posix(), compress_type=kind); files += 1
            z.writestr("backup.json", json.dumps({"made": stamp, "folders": FOLDERS, "files": files, "app": "DataYade"}, indent=1))
    print(f"Backed up {files} files to {target} ({human(target.stat().st_size)})")
    return target


def api_running(port: int = 8000) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def restore(zip_path: Path, data: Path = DATA, check_api: bool = True) -> Path:
    if not zip_path.is_file():
        sys.exit(f"No such backup: {zip_path}")
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if DB not in names or "backup.json" not in names:
            sys.exit("That zip isn't a DataYade backup (no dataYade.db / backup.json in it).")
        bad = [n for n in names if n.startswith("/") or ".." in Path(n).parts or ":" in n]
        if bad:
            sys.exit(f"Refusing a backup with unsafe paths in it: {bad[:3]}")
        if check_api and data.resolve() == DATA.resolve() and api_running():
            sys.exit("DataYade is running: stop it first (Ctrl+C in its window), then restore.")
        data.mkdir(parents=True, exist_ok=True)
        aside = data / f"before-restore-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}"
        moved = []
        for name in [DB, DB + "-wal", DB + "-shm", *FOLDERS]:
            p = data / name
            if p.exists():
                aside.mkdir(exist_ok=True)
                shutil.move(str(p), str(aside / name)); moved.append(name)
        z.extractall(data, members=[n for n in names if n != "backup.json"])
    print(f"Restored {len(names) - 1} files from {zip_path.name} into {data}")
    if moved:
        print(f"What was there before is kept in {aside} ({', '.join(moved)}); delete it yourself once you're happy.")
    return aside


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("backup", "restore") or (sys.argv[1] == "restore" and len(sys.argv) < 3):
        sys.exit(__doc__)
    if sys.argv[1] == "backup":
        backup(Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "backups")
    else:
        restore(Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else DATA)
