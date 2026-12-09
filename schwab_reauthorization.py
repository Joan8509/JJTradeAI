"""Prepare existing loopback OAuth receivers. No login, broker or trading calls."""
from pathlib import Path
from threading import Lock
import socket
import subprocess
import sys
from urllib.request import build_opener, HTTPSHandler, ProxyHandler

ROOT = Path(__file__).resolve().parent
PROFILES = {
    'data': (8182, 'start_schwab_local_https.ps1'),
    'account': (8186, 'start_schwab_accounts_https.ps1'),
}
_lock = Lock()
_launches = {}


def start_url(profile):
    port, _ = PROFILES[profile]
    return f'https://127.0.0.1:{port}/schwab/start'


def receiver_ready(profile):
    port, _ = PROFILES[profile]
    try:
        # Use Windows trust, exact loopback and no proxy; never fetch /start.
        opener = build_opener(ProxyHandler({}), HTTPSHandler())
        with opener.open(f'https://127.0.0.1:{port}/schwab/health', timeout=1) as response:
            body = response.read(256).decode('utf-8')
            return response.status == 200 and body.startswith('LOCAL_RECEIVER_READY;') and 'authorization_enabled=true' in body
    except Exception:
        return False


def receiver_launch_finished(profile):
    """A stopped helper is not an access still being prepared. No launch/I/O."""
    PROFILES[profile]
    with _lock:
        child = _launches.get(profile)
        return child is not None and child.poll() is not None


def prepare_receiver(profile):
    """One fixed, hidden Windows helper; bounded lifetime and no browser launch."""
    port, script = PROFILES[profile]  # Reject arbitrary input before I/O.
    with _lock:
        if receiver_ready(profile):
            return 'READY'
        previous = _launches.get(profile)
        if previous is not None and previous.poll() is None:
            return 'STARTING'
        if sys.platform != 'win32':
            return 'UNAVAILABLE'
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.2):
                return 'UNAVAILABLE'  # Occupied by another or health-only server.
        except OSError:
            pass
        try:
            executable = Path(r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe')
            _launches[profile] = subprocess.Popen(
                [str(executable), '-NoProfile', '-File', str(ROOT/'scripts'/script),
                 '-DurationSeconds', '1800'], cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            return 'STARTING'
        except Exception:
            return 'UNAVAILABLE'
