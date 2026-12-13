"""One-use in-process evidence of an already durable atomic entry claim.

Never survives a restart or grants a broker order. Both transport guards still
read the current journal and validate the live request before any HTTP.
"""
from copy import deepcopy
from threading import Lock


class PreparedEntryClaim:
    def __init__(self,ledger,row,seal):
        if seal is not ledger._entry_claim_seal:
            raise ValueError('LIVE_ENTRY_CLAIM_INVALID')
        self._ledger=ledger;self._row=deepcopy(row);self._seal=seal
        self._used=False;self._lock=Lock()

    def snapshot(self):return deepcopy(self._row)

    def take(self,ledger,binding,identity):
        with self._lock:
            if (self._used or ledger is not self._ledger or self._seal is not ledger._entry_claim_seal
                    or self._row.get('account')!=binding or self._row.get('id')!=identity
                    or self._row.get('state')!='SUBMITTING' or self._row.get('instruction')!='BUY_TO_OPEN'):
                raise ValueError('LIVE_ENTRY_CLAIM_INVALID')
            self._used=True
            return deepcopy(self._row)
