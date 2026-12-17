"""Bounded thread/process serialization for REAL-only encrypted state files."""
from contextlib import contextmanager
from threading import Lock,RLock
from copy import deepcopy
from collections import OrderedDict
import time,json,os

from schwab_connection import EncryptedSchwabStore,SchwabError


def _process_sid():
    """Current process token, matching whoami's child identity without spawning it."""
    import ctypes
    from ctypes import wintypes as w
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    api=ctypes.WinDLL('advapi32',use_last_error=True)
    kernel.GetCurrentProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE]
    kernel.LocalFree.argtypes=[w.HLOCAL];kernel.LocalFree.restype=w.HLOCAL
    api.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,ctypes.POINTER(w.HANDLE)]
    api.GetTokenInformation.argtypes=[w.HANDLE,w.DWORD,w.LPVOID,w.DWORD,ctypes.POINTER(w.DWORD)]
    api.ConvertSidToStringSidW.argtypes=[w.LPVOID,ctypes.POINTER(w.LPWSTR)]
    token=w.HANDLE();text=w.LPWSTR()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(),8,ctypes.byref(token)):
        raise SchwabError('DPAPI_OWNER_REQUIRED')
    try:
        size=w.DWORD()
        api.GetTokenInformation(token,1,None,0,ctypes.byref(size))
        if not 0<size.value<=65536:raise SchwabError('DPAPI_OWNER_REQUIRED')
        buffer=ctypes.create_string_buffer(size.value)
        if not api.GetTokenInformation(token,1,buffer,size.value,ctypes.byref(size)):
            raise SchwabError('DPAPI_OWNER_REQUIRED')
        sid=ctypes.cast(buffer,ctypes.POINTER(w.LPVOID)).contents.value
        if not api.ConvertSidToStringSidW(sid,ctypes.byref(text)):
            raise SchwabError('DPAPI_OWNER_REQUIRED')
        return text.value
    finally:
        if text:kernel.LocalFree(ctypes.cast(text,w.HLOCAL))
        kernel.CloseHandle(token)

_registry_lock=Lock()
_locks={}
_decoded_lock=Lock()
_decoded_publications=OrderedDict()
CURRENT_PUBLICATION_REVISION=1
LOCK_WAIT_SECONDS=2.
BOUNDED_MUTEX_REVISION=1


def load_display_document(store):
    """Read an atomic publication without a writer lock, for display only.

    Windows can briefly deny opening a file while it is replaced. Retry that
    sharing race only (150ms total); never cache or reuse an earlier document.
    Identity/decryption/format errors propagate immediately.
    """
    for delay in (.005,.01,.02,.04,.075,None):
        try:return store.load()
        except OSError as error:
            # Python's Windows CRT sometimes maps the same sharing race to
            # EACCES without preserving winerror. Permanent denial still fails
            # after this small budget; no ownership/decryption check is skipped.
            access_race=(getattr(error,'winerror',None) in (5,32,33) or
                         isinstance(error,PermissionError) and error.errno==13)
            if not access_race or delay is None:raise
            time.sleep(delay)


@contextmanager
def _byte_lock(path):
    """Same byte-zero protocol, without append/write/flush on every read."""
    import msvcrt
    lockpath=path.with_suffix('.lock')
    try:handle=lockpath.open('r+b')
    except FileNotFoundError:
        with lockpath.open('a+b') as initial:
            if initial.tell()==0:initial.write(b'0');initial.flush()
        handle=lockpath.open('r+b')
    acquired=False
    try:
        handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1);acquired=True
        yield
    finally:
        try:
            if acquired:
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
        finally:handle.close()


class RealEncryptedStore(EncryptedSchwabStore):
    # Only explicitly opted-in execution documents. OAuth/credential stores
    # always keep their original load path. No timestamp or TTL grants reuse.
    reuse_identical_publication=False

    def load(self):
        if not self.reuse_identical_publication:return super().load()
        return deepcopy(self._current_decoded_publication())

    def _current_decoded_publication(self):
        """Internal read-only document; never expose it to a caller or writer.

        Fresh owner and complete ciphertext on EVERY invocation. Cached decoded
        objects are immutable here: all public results are copied. This allows
        a narrow journal projection without copying archival events.
        """
        if not self.reuse_identical_publication:raise ValueError('PUBLICATION_REUSE_NOT_ENABLED')
        sid=self._owner()  # Validate the CURRENT process identity on every read.
        ciphertext=self.path.read_bytes()  # A fresh complete atomic publication.
        key=os.path.normcase(os.path.abspath(self.path))
        if _decoded_lock.acquire(blocking=False):
            try:
                prior=_decoded_publications.get(key)
                if prior is not None and prior[0]==sid and prior[1]==ciphertext:
                    _decoded_publications.move_to_end(key)
                    return prior[2]
            finally:_decoded_lock.release()
        from telegram_alerts import _protect
        document=json.loads(_protect(ciphertext,decrypt=True).decode())
        if document.get('owner_sid')!=sid or document.get('format')!=1:
            raise SchwabError('VAULT_IDENTITY_MISMATCH')
        if _decoded_lock.acquire(blocking=False):
            try:
                _decoded_publications[key]=(sid,ciphertext,document)
                _decoded_publications.move_to_end(key)
                while len(_decoded_publications)>8:_decoded_publications.popitem(last=False)
            finally:_decoded_lock.release()
        return document

    def _current_owned_request_rows(self,binding,purpose):
        """Journal-only projection. Its caller retains the normal writer lock.

        Validate the full shape, then copy EVERY owned request (holds, reserves
        and unknown submissions included). Omit only archival events and other
        accounts; no state or permission is reused by time.
        """
        document=self._current_decoded_publication()
        if (document.get('purpose')!=purpose or not isinstance(document.get('requests'),dict)
                or not isinstance(document.get('events'),list)):
            raise ValueError('ORDER_JOURNAL_INVALID')
        return deepcopy([row for row in document['requests'].values() if row['account']==binding])

    def _replace_file(self,temporary):
        # Windows readers/antivirus can briefly deny replacement of a closed
        # encrypted file. Retry only the atomic publication, under our existing
        # file lock; never repeat encryption, a transaction body or broker HTTP.
        for attempt,delay in enumerate((.01,.025,.05,.1,.2,.4,0)):
            try:
                temporary.replace(self.path)
                return
            except OSError as error:
                if getattr(error,'winerror',None) not in (5,32,33) or attempt==6:
                    raise
                time.sleep(delay)

    @staticmethod
    def _owner():
        sid=_process_sid()
        if not isinstance(sid,str) or not sid.startswith('S-1-') or not sid.endswith('-500'):
            raise SchwabError('DPAPI_OWNER_REQUIRED')
        return sid

    @contextmanager
    def locked(self):
        key=str(self.path.resolve()).lower()
        with _registry_lock:mutex=_locks.setdefault(key,RLock())
        # Separate owners/readers can briefly hold the Windows byte lock. Retry
        # acquisition only, never the body of a committed write or HTTP action.
        deadline=time.monotonic()+LOCK_WAIT_SECONDS
        if not mutex.acquire(timeout=LOCK_WAIT_SECONDS):
            raise SchwabError('LIVE_STORAGE_LOCK_UNAVAILABLE')
        try:
            while True:
                manager=_byte_lock(self.path)
                try:manager.__enter__();break
                except OSError:
                    if time.monotonic()>=deadline:raise
                    time.sleep(.01)
            try:yield
            finally:manager.__exit__(None,None,None)
        finally:mutex.release()
