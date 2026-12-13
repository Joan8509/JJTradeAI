"""Scheduled research observer: source RO, private results, research-only Telegram.

No broker HTTP/OAuth, execution imports or production configuration writes.
Only network capability is Telegram sendMessage using a dedicated protected key.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import base64
import ctypes
from ctypes import wintypes
import json
import os
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from opening_range_observer import (MarketReader, ResearchStore, Observer, send_one,
                                    send_activation_notice, PROTOCOL, encoded)

DEFAULT_PRIVATE = ROOT/'exports/private_runtime/opening_range_observer'


def machine_protect(data, *, decrypt=False):
    """Dedicated Telegram-only vault. LocalMachine scope, Administrator/SYSTEM ACL.

    No Schwab/API account credentials are copied. Vault creation is deployment,
    not part of normal research operation.
    """
    class Blob(ctypes.Structure):
        _fields_ = [('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    library = ctypes.WinDLL('crypt32',use_last_error=True)
    method = library.CryptUnprotectData if decrypt else library.CryptProtectData
    method.argtypes = [ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,
                       ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    method.restype = wintypes.BOOL
    if not method(ctypes.byref(source),None,None,None,None,1 if decrypt else 5,ctypes.byref(result)):
        raise ValueError('RESEARCH_NOTICE_KEY_UNAVAILABLE')
    try:
        return ctypes.string_at(result.data,result.size)
    finally:
        free = ctypes.WinDLL('kernel32').LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(result.data,ctypes.c_void_p))


def sender(private):
    # Dedicated key only, deliberately no import of owner runtime or OAuth.
    from telegram_alerts import call
    vault = json.loads(machine_protect((private/'telegram.dpapi').read_bytes(),decrypt=True))
    def send(text):
        return call(vault['token'],'sendMessage',chat_id=vault['chat_id'],text=text)
    return send


def atomic_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(encoded(value),encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private',type=Path,default=DEFAULT_PRIVATE)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--check-notice-key',action='store_true')
    args = parser.parse_args()
    private = args.private.resolve()
    config = json.loads((private/'config.json').read_text(encoding='utf-8'))
    if (config.get('authority') != 'OBSERVATION_ONLY' or config.get('orders_enabled') is not False
            or config.get('enabled') is not True or config.get('protocol') != PROTOCOL):
        raise ValueError('OBSERVER_CONFIG_INVALID')
    if args.check_notice_key:
        sender(private)
        print('{"notice_key_readable":true,"network_used":false}')
        return 0
    import msvcrt
    with (private/'observer.lock').open('a+b') as lock:
        if lock.tell()==0:
            lock.write(b'0');lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('{"state":"ALREADY_RUNNING"}')
            return 0
        # Below-normal CPU priority belongs to this process alone. Windows
        # background I/O mode starves even indexed reads and produces false
        # wall-clock SQL timeouts; do not apply it to this observational worker.
        k = ctypes.WinDLL('kernel32',use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetPriorityClass.argtypes = [wintypes.HANDLE,wintypes.DWORD]
        background = bool(k.SetPriorityClass(k.GetCurrentProcess(),0x4000))
        clock = lambda: datetime.now(timezone.utc)
        archive = private/'research.sqlite3'
        store = ResearchStore(archive,started_at=config['started_at'],symbols=config['symbols'])
        observer = Observer(MarketReader(ROOT/'exports/market_data.db'),store,symbols=config['symbols'],clock=clock)
        notices = dict(state='STARTING',checked_at=None)
        stop = threading.Event()
        def notify_loop():
            try:
                send = sender(private)
            except Exception:
                notices.update(state='NOTICE_KEY_UNAVAILABLE',checked_at=clock().isoformat())
                return
            if config.get('activation_notice') is True:
                send_activation_notice(store,send)
            while not stop.is_set():
                try:
                    value = send_one(store,send,now=clock())
                    notices.update(state=value,checked_at=clock().isoformat())
                except Exception:
                    notices.update(state='NOTICE_RETRY_LOCAL',checked_at=clock().isoformat())
                stop.wait(1.2)
        notifier = threading.Thread(target=notify_loop,name='opening-range-research-notices',daemon=True)
        notifier.start()
        source_quotes = ROOT/'exports/trade_review/option_evidence/quotes.sqlite3'
        previous_save = 0
        try:
            while True:
                if (private/'stop.request').exists():
                    break
                began = time.monotonic()
                try:
                    status = observer.cycle()
                    if began-previous_save >= 5:
                        try:
                            store.copy_quotes(source_quotes,symbols=config['symbols'])
                            option_archive = 'PASSIVE_READ_OK'
                        except Exception:
                            option_archive = 'PASSIVE_READ_UNAVAILABLE'
                        status.update(cycle_started_at=status['checked_at'],checked_at=clock().isoformat(),
                                      pid=os.getpid(),below_normal_cpu_priority=background,
                                      notices=dict(notices,worker_alive=notifier.is_alive()),
                                      activation_notice=store.metadata('activation_notice'),
                                      option_archive=option_archive,summary=store.summary())
                        atomic_json(private/'heartbeat.json',status)
                        previous_save = began
                except Exception as error:
                    atomic_json(private/'heartbeat.json',dict(state='SOURCE_READ_UNAVAILABLE',
                                checked_at=clock().isoformat(),pid=os.getpid(),orders_enabled=False,
                                authority='OBSERVATION_ONLY',notices=dict(notices),
                                error_type=type(error).__name__,sqlite_code=getattr(error,'sqlite_errorname',None)))
                if args.once:
                    print(encoded(dict(state='OBSERVATION_CYCLE_COMPLETED',orders_enabled=False)))
                    break
                # Low-priority independent polling, no source write or wakeup of REAL.
                stop.wait(2)
        finally:
            stop.set()
        return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        print('{"state":"OBSERVER_UNAVAILABLE","orders_enabled":false}',flush=True)
        raise SystemExit(2)
