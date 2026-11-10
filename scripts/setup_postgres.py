import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PG_DIR = os.path.join(BASE_DIR, "pgsql")
PGDATA_DIR = os.path.join(BASE_DIR, "pgdata")
ZIP_PATH = os.path.join(BASE_DIR, "postgres-16-binaries.zip")

URL = "https://get.enterprisedb.com/postgresql/postgresql-16.4-1-windows-x64-binaries.zip"


def download_progress(block_num, block_size, total_size):
    downloaded = block_num * block_size
    percent = (downloaded / total_size) * 100 if total_size > 0 else 0
    mb_down = downloaded / (1024 * 1024)
    mb_total = total_size / (1024 * 1024)
    if block_num % 1000 == 0 or downloaded >= total_size:
        print(f"\r[*] Downloading PostgreSQL: {mb_down:.1f} / {mb_total:.1f} MB ({percent:.1f}%)", end="", flush=True)


def ensure_postgres():
    # 1. Check if already running on port 5432
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect(("127.0.0.1", 5432))
        s.close()
        print("[+] PostgreSQL is already running on 127.0.0.1:5432!")
        return
    except Exception:
        pass

    # 2. Check if pgsql binaries exist
    pg_bin = os.path.join(PG_DIR, "bin")
    initdb = os.path.join(pg_bin, "initdb.exe")
    pg_ctl = os.path.join(pg_bin, "pg_ctl.exe")

    if not os.path.exists(initdb):
        if not os.path.exists(ZIP_PATH):
            print(f"[*] Downloading portable PostgreSQL 16 from EnterpriseDB...")
            opener = urllib.request.build_opener()
            opener.addheaders = [("User-Agent", "Mozilla/5.0")]
            urllib.request.install_opener(opener)
            urllib.request.urlretrieve(URL, ZIP_PATH, reporthook=download_progress)
            print("\n[+] Download complete.")

        print("[*] Extracting PostgreSQL binaries...")
        with zipfile.ZipFile(ZIP_PATH, "r") as z:
            z.extractall(BASE_DIR)
        print("[+] Extraction complete.")

        if os.path.exists(ZIP_PATH):
            os.remove(ZIP_PATH)

    # 3. Initialize data directory if not exists
    if not os.path.exists(os.path.join(PGDATA_DIR, "PG_VERSION")):
        print(f"[*] Initializing database cluster at {PGDATA_DIR}...")
        cmd = [
            initdb,
            "-D", PGDATA_DIR,
            "-U", "postgres",
            "-A", "trust",
            "--encoding=UTF8",
        ]
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print("[!] initdb failed.")
            sys.exit(1)
        print("[+] Database cluster initialized.")

    # 4. Start PostgreSQL
    print("[*] Starting PostgreSQL server...")
    log_file = os.path.join(PGDATA_DIR, "server.log")
    cmd = [
        pg_ctl,
        "-D", PGDATA_DIR,
        "-l", log_file,
        "start",
    ]
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print("[!] pg_ctl start failed.")
        sys.exit(1)

    # Wait for ready
    time.sleep(2)
    print("[+] PostgreSQL is running and ready on 127.0.0.1:5432!")


if __name__ == "__main__":
    ensure_postgres()
