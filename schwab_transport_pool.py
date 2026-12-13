"""Share request spacing/Retry-After across data clients in one process.

No credential, OAuth result, response or trading authority is cached here.
Separate processes remain separate; this is not a claim of a global quota.
"""
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from schwab_connection import SchwabTransport

REVISION=1
_lock=Lock()
_transports=OrderedDict()


def shared_data_transport(client_id):
    if not isinstance(client_id,str) or not 1<=len(client_id)<=256:
        raise ValueError('MARKET_CLIENT_ID_INVALID')
    key=sha256(client_id.encode()).digest()
    with _lock:
        transport=_transports.get(key)
        if transport is None:
            transport=SchwabTransport();transport.shared_data_budget_revision=REVISION
            _transports[key]=transport
            while len(_transports)>8:_transports.popitem(last=False)
        _transports.move_to_end(key)
        return transport
