"""AgentGuard unified developer task runner and CLI."""

import asyncio
import os
import shutil
import subprocess
import sys
import time
import zipfile
from urllib.parse import urlparse
import asyncpg

# Add project root to sys.path
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from backend.app.core.config import settings


def parse_db_url(url: str):
    cleaned = url.replace("postgresql+asyncpg://", "postgresql://")
    parsed = urlparse(cleaned)
    return {
        "user": parsed.username or "postgres",
        "password": parsed.password or "postgres",
        "host": parsed.hostname or "127.0.0.1",
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip("/") or "agentguard",
    }


async def create_database_if_not_exists():
    db_config = parse_db_url(settings.database_url.get_secret_value())
    admin_config = parse_db_url(settings.admin_database_url.get_secret_value())

    target_db = db_config["database"]
    print(f"[*] Checking database '{target_db}' on {admin_config['host']}:{admin_config['port']}...")

    try:
        conn = await asyncpg.connect(
            user=admin_config["user"],
            password=admin_config["password"],
            host=admin_config["host"],
            port=admin_config["port"],
            database=admin_config["database"],
        )
    except Exception as e:
        print(f"[!] Could not connect to PostgreSQL admin database: {e}")
        print("\nEnsure PostgreSQL is running on 127.0.0.1:5432.")
        sys.exit(1)

    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", target_db
        )
        if not exists:
            print(f"[*] Database '{target_db}' does not exist. Creating...")
            await conn.execute(f'CREATE DATABASE "{target_db}"')
            print(f"[+] Database '{target_db}' created successfully.")
        else:
            print(f"[+] Database '{target_db}' already exists.")
    finally:
        await conn.close()


def run_migrations():
    print("[*] Running Alembic migrations...")
    cmd = [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"]
    res = subprocess.run(cmd, cwd=BASE_DIR)
    if res.returncode != 0:
        print("[!] Migration failed.")
        sys.exit(res.returncode)
    print("[+] Migrations applied successfully.")


def dev_api():
    print(f"[*] Starting AgentGuard API server on {settings.host}:{settings.port}...")
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--reload",
        "--host",
        settings.host,
        "--port",
        str(settings.port),
    ]
    subprocess.run(cmd, cwd=BASE_DIR)


def dev_web():
    print("[*] Starting AgentGuard Frontend (Next.js) dev server...")
    frontend_dir = os.path.join(BASE_DIR, "frontend")
    cmd = ["npm.cmd" if sys.platform == "win32" else "npm", "run", "dev"]
    subprocess.run(cmd, cwd=frontend_dir)


def dev():
    print("[*] Starting concurrent API and Frontend dev servers...")
    # Spawn both subprocesses
    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--reload",
        "--host",
        settings.host,
        "--port",
        str(settings.port),
    ]
    web_cmd = ["npm.cmd" if sys.platform == "win32" else "npm", "run", "dev"]
    
    api_proc = subprocess.Popen(api_cmd, cwd=BASE_DIR)
    web_proc = subprocess.Popen(web_cmd, cwd=os.path.join(BASE_DIR, "frontend"))
    try:
        api_proc.wait()
        web_proc.wait()
    except KeyboardInterrupt:
        api_proc.terminate()
        web_proc.terminate()


def seed_basics_task(project_slug: str = None):
    print("[*] Running seed-basics...")
    from scripts.seed_basics import seed_basics
    res = asyncio.run(seed_basics(project_slug=project_slug))
    print(f"[+] seed-basics completed successfully: {res}")


def seed_demo_task():
    print("[*] Running seed-demo...")
    from scripts.seed_demo import seed_demo
    res = asyncio.run(seed_demo())
    print(f"[+] seed-demo completed successfully: {res}")


def gen_api():
    print("[*] Exporting openapi.json and generating frontend types...")
    export_cmd = [sys.executable, "scripts/export_openapi.py"]
    res = subprocess.run(export_cmd, cwd=BASE_DIR)
    if res.returncode != 0:
        print("[!] openapi.json export failed.")
        sys.exit(res.returncode)

    frontend_dir = os.path.join(BASE_DIR, "frontend")
    gen_cmd = [
        "npx.cmd" if sys.platform == "win32" else "npx",
        "openapi-typescript",
        "../openapi.json",
        "-o",
        "src/lib/api/schema.d.ts",
    ]
    res2 = subprocess.run(gen_cmd, cwd=frontend_dir)
    if res2.returncode != 0:
        print("[!] Frontend type generation failed.")
        sys.exit(res2.returncode)
    print("[+] API contracts synchronized successfully.")


def verify(phase: str):
    print(f"[*] Running verification for Phase {phase}...")
    script_path = os.path.join(BASE_DIR, "scripts", f"verify_phase{phase}.py")
    if not os.path.exists(script_path):
        print(f"[!] Verification script not found: {script_path}")
        sys.exit(1)
    res = subprocess.run([sys.executable, script_path], cwd=BASE_DIR)
    sys.exit(res.returncode)


def verify_all():
    print("[*] Running comprehensive Consolidated Verification...")
    script_path = os.path.join(BASE_DIR, "scripts", "verify_all.py")
    if not os.path.exists(script_path):
        print(f"[!] verify_all.py not found: {script_path}")
        sys.exit(1)
    res = subprocess.run([sys.executable, script_path], cwd=BASE_DIR)
    sys.exit(res.returncode)


def doctor():
    print("==================================================")
    print("  AgentGuard AI — Environment Diagnostics")
    print("==================================================")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")

    # Node & npm
    try:
        node_v = subprocess.check_output(["node", "--version"]).decode().strip()
        print(f"Node.js: {node_v}")
    except Exception:
        print("Node.js: [!] Not detected in PATH")

    try:
        npm_cmd = "npm.cmd" if sys.platform == "win32" else "npm"
        npm_v = subprocess.check_output([npm_cmd, "--version"]).decode().strip()
        print(f"npm: {npm_v}")
    except Exception:
        print("npm: [!] Not detected in PATH")

    # PostgreSQL
    db_config = parse_db_url(settings.database_url.get_secret_value())
    print(f"Target DB: {db_config['host']}:{db_config['port']}/{db_config['database']}")
    async def check_pg():
        try:
            conn = await asyncpg.connect(
                user=db_config["user"],
                password=db_config["password"],
                host=db_config["host"],
                port=db_config["port"],
                database=db_config["database"],
                timeout=5.0,
            )
            v = await conn.fetchval("SELECT version()")
            await conn.close()
            print(f"PostgreSQL Connection: [+] OK ({v.split()[0]} {v.split()[1]})")
        except Exception as e:
            print(f"PostgreSQL Connection: [!] FAILED: {e}")

    asyncio.run(check_pg())


def package():
    zip_name = "agentguard-ai.zip"
    zip_path = os.path.join(BASE_DIR, zip_name)
    print(f"[*] Packaging repository into '{zip_name}'...")

    exclude_dirs = {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        ".next",
        "__pycache__",
        "pgdata",
        "pgsql",
        ".pytest_cache",
        ".system_generated",
    }
    exclude_files = {
        zip_name,
        ".env",
        ".env.local",
    }
    exclude_exts = {".pyc", ".pyo", ".pyd"}

    file_count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(BASE_DIR):
            dirs[:] = [d for d in dirs if d not in exclude_dirs and not d.startswith(".next")]
            for file in files:
                if file in exclude_files:
                    continue
                if any(file.endswith(ext) for ext in exclude_exts):
                    continue
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, BASE_DIR)
                zf.write(full_path, rel_path)
                file_count += 1

    size_mb = os.path.getsize(zip_path) / (1024 * 1024)
    print(f"[+] Packaged {file_count} files into '{zip_name}' ({size_mb:.2f} MB).")


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/tasks.py [setup|migrate|dev-api|dev-web|dev|seed-basics|seed-demo|gen-api|verify-all|doctor|package|verify <N>]")
        sys.exit(1)

    command = sys.argv[1].lower()

    if command == "setup":
        asyncio.run(create_database_if_not_exists())
        run_migrations()
        print("\n[+] Setup completed successfully!")
    elif command == "migrate":
        run_migrations()
    elif command == "dev-api":
        dev_api()
    elif command == "dev-web":
        dev_web()
    elif command == "dev":
        dev()
    elif command == "seed-basics":
        slug = sys.argv[2] if len(sys.argv) > 2 else None
        seed_basics_task(slug)
    elif command == "seed-demo":
        seed_demo_task()
    elif command == "gen-api":
        gen_api()
    elif command == "verify-all":
        verify_all()
    elif command == "doctor":
        doctor()
    elif command == "package":
        package()
    elif command == "verify":
        phase = sys.argv[2] if len(sys.argv) > 2 else "1"
        verify(phase)
    else:
        print(f"[!] Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
