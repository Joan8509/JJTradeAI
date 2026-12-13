"""One-use process-local proof of an already durable owned-close claim."""
from copy import deepcopy
from threading import Lock


class PreparedExitClaim:
    def __init__(self,ledger,row,seal):
        if seal is not ledger._exit_claim_seal:raise ValueError('LIVE_EXIT_CLAIM_INVALID')
        self._ledger=ledger;self._row=deepcopy(row);self._seal=seal
        self._used=False;self._lock=Lock()

    def snapshot(self):return deepcopy(self._row)

    def take(self,ledger,binding,identity):
        with self._lock:
            if (self._used or ledger is not self._ledger or self._seal is not ledger._exit_claim_seal
                    or self._row.get('account')!=binding or self._row.get('id')!=identity
                    or self._row.get('state')!='SUBMITTING' or self._row.get('instruction')!='SELL_TO_CLOSE'
                    or not self._row.get('parent_id') or self._row.get('exit_role')):
                raise ValueError('LIVE_EXIT_CLAIM_INVALID')
            self._used=True
            return deepcopy(self._row)
