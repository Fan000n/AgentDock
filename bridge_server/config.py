import json
import os
import secrets
import socket
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def _load_env_file() -> None:
    if not ENV_FILE.exists():
        return
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def detect_lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _get_or_create_token() -> str:
    existing = os.environ.get("AGENTDOCK_TOKEN", "").strip()
    if existing:
        return existing
    token = secrets.token_urlsafe(32)
    lines = []
    if ENV_FILE.exists():
        lines = [
            ln
            for ln in ENV_FILE.read_text(encoding="utf-8").splitlines()
            if not ln.strip().startswith("AGENTDOCK_TOKEN=")
        ]
    lines.append(f"AGENTDOCK_TOKEN={token}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return token


_load_env_file()

HOST = os.environ.get("AGENTDOCK_HOST", "0.0.0.0")
PORT = int(os.environ.get("AGENTDOCK_PORT", "8787"))
PUBLIC_HOST = os.environ.get("AGENTDOCK_PUBLIC_HOST", "").strip() or detect_lan_ip()
BASE_URL = f"http://{PUBLIC_HOST}:{PORT}"
TOKEN = _get_or_create_token()
# 0 means wait indefinitely (never auto-approve or auto-deny).
APPROVAL_TIMEOUT_SECONDS = int(os.environ.get("AGENTDOCK_APPROVAL_TIMEOUT", "0"))


def build_pairing_payload() -> dict:
    return {
        "name": os.environ.get("AGENTDOCK_NAME", socket.gethostname()),
        "base_url": BASE_URL,
        "token": TOKEN,
    }


def print_pairing_qr() -> None:
    import qrcode

    payload = json.dumps(build_pairing_payload(), separators=(",", ":"))
    qr = qrcode.QRCode(border=1)
    qr.add_data(payload)
    qr.make(fit=True)

    print("\n=== AgentDock Bridge Pairing ===")
    print(f"URL:   {BASE_URL}")
    print(f"Token: {TOKEN}")
    print(f"Saved: {ENV_FILE} (git-ignored)\n")
    qr.print_ascii(invert=True)
    print("================================\n")