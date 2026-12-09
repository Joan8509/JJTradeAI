"""One fresh-price attempt after proven non-execution, never uncertain HTTP.

Never renews a strategy clock or authorizes a contract, price, funds or POST.
The queue, preview, ledger and transport retain their existing checks.
"""
from datetime import datetime,timedelta
import re
from schwab_connection import aware

REVISION=3

def intent_for(key,previous=None):
    if previous is None:return key
    if not isinstance(previous,str) or not re.fullmatch('[a-f0-9]{32}',previous):
        raise ValueError('ENTRY_REQUOTE_PARENT_INVALID')
    return key+':REQUOTE:'+previous

def eligible(previous,now):
    signal=previous.get('entry_signal')
    issues=previous.get('issues',[])
    canceled=(previous.get('state')=='CANCELED' and previous.get('terminal_state')=='CANCELED'
        and bool(previous.get('broker_id')) and not issues)
    unsent=(previous.get('state')=='EXPIRED' and previous.get('terminal_state')=='EXPIRED'
        and not previous.get('broker_id') and (issues==['LOCAL_REQUEST_NOT_DISPATCHED']
            or isinstance(issues,list) and len(issues)==2 and issues[0]=='ORDER_HTTP_NOT_ATTEMPTED'
            and isinstance(issues[1],str) and re.fullmatch('[A-Z_]{1,100}',issues[1]) is not None))
    if (previous.get('instruction')!='BUY_TO_OPEN' or not (canceled or unsent)
            or previous.get('fills') or previous.get('entry_retry_of')
            or not isinstance(signal,dict) or set(signal)!={'key','first_at'}):return False
    try:
        first=aware(datetime.fromisoformat(signal['first_at']))
        return first<=aware(now)<first+timedelta(seconds=30)
    except (ValueError,TypeError,KeyError):return False

def parent_matches(previous,row,now):
    return (eligible(previous,now) and previous.get('account')==row.get('account')
        and previous.get('entry_signal')==row.get('entry_signal')
        and previous.get('contract')==row.get('contract')
        and previous.get('quantity')==row.get('quantity')
        and previous.get('exit_plan')==row.get('exit_plan')
        and previous.get('entry_requote_request')==row.get('id'))
