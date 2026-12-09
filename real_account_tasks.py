"""One explicit account read per browser, outside the UI render thread.

No Streamlit state, selection registration, trading control or order access.
The UI must recheck the selected reference before accepting a completion.
"""
from threading import Lock, Thread


class AccountReadTask:
    def __init__(self):
        self._lock=Lock()
        self._busy=False
        self._result=None

    @property
    def busy(self):
        with self._lock:return self._busy

    def start(self,reader,operation,reference=None):
        if operation not in ('inventory','snapshot'):
            raise ValueError('ACCOUNT_READ_OPERATION_INVALID')
        with self._lock:
            if self._busy or self._result is not None:return False
            self._busy=True
        def read():
            result=dict(operation=operation,reference=reference,error=False)
            try:
                if operation=='inventory':
                    inventory=reader.load_accounts()
                    if (not inventory or inventory.get('state')!='ACCOUNTS_READABLE' or
                            reference not in {row['ref'] for row in inventory['choices']}):
                        result['reference']=None
                if result['reference'] is not None:
                    reader.load_snapshot(reference)
            except Exception:
                result['error']=True  # No exception text or broker bodies.
            finally:
                with self._lock:
                    self._result=result
                    self._busy=False
        try:
            Thread(target=read,name='JJTrade-account-display-read',daemon=True).start()
        except Exception:
            with self._lock:self._busy=False
            raise
        return True

    def take_result(self):
        with self._lock:
            result=self._result
            self._result=None
            return result
