"""Independent owner monitor. Broker GET only at preopening checkpoints."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import closing
import json,os,sqlite3,sys,time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from schwab_connection_watch import ConnectionWatch,OpeningCache,ET


def future_opening(now):
    with closing(sqlite3.connect((ROOT/'exports/market_data.db').resolve().as_uri()+'?mode=ro',uri=True,timeout=.05)) as db:
        db.execute('PRAGMA query_only=ON')
        deadline=time.monotonic()+.2
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),100)
        rows=db.execute('SELECT opens_at FROM market_sessions WHERE session_date>=? ORDER BY session_date LIMIT 10',
            (now.astimezone(ET).date().isoformat(),)).fetchall()
    return next((opening for row in rows if (opening:=datetime.fromisoformat(row[0]))>now),None)


def services():
    from real_live_storage import load_display_document,RealEncryptedStore
    from real_account_readonly import AccountReadOnlyStore,owner_account_client
    from real_live_control import RealHostStatusStore
    from schwab_connection import OAuthConfig,SchwabOAuth,SchwabReadOnlyClient
    def metadata():
        result={}
        for profile,store in [('data',RealEncryptedStore()),('account',AccountReadOnlyStore())]:
            try:
                value=load_display_document(store)
                product='MARKET_DATA_ONLY' if profile=='data' else 'ACCOUNTS_READ_ONLY'
                if value.get('api_product')!=product or value.get('real_orders_enabled') is not False:raise ValueError
                tokens=value.get('tokens') or {}
                result[profile]=dict(authorization_started_at=tokens.get('authorization_started_at'))
            except Exception:result[profile]={}
        return result
    def host():
        try:return load_display_document(RealHostStatusStore())
        except Exception:return {}
    def verify(profile):
        try:
            now=datetime.now(timezone.utc)
            if profile=='account':
                client=owner_account_client()
                from real_account_readonly import account_rows
                if not account_rows(client.accounts(now)):raise ValueError
            else:
                store=RealEncryptedStore();value=load_display_document(store)
                if value.get('api_product')!='MARKET_DATA_ONLY' or value.get('real_orders_enabled') is not False:raise ValueError
                client=SchwabReadOnlyClient(SchwabOAuth(OAuthConfig(**value['oauth_config']),store))
                quotes=client.quotes(['AAPL','SPY'],now)
                if not all(quotes.get(symbol) for symbol in ('AAPL','SPY')):raise ValueError
            return dict(state='CURRENT',checked_at=datetime.now(timezone.utc).isoformat())
        except Exception as error:
            code=getattr(error,'code',None)
            result=dict(state='REAUTHORIZE' if code in ('AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED') else 'UNKNOWN',
                checked_at=datetime.now(timezone.utc).isoformat())
            if code=='RATE_LIMITED':
                result['retry_at']=(datetime.now(timezone.utc)+timedelta(seconds=max(300,getattr(error,'retry_after_seconds',None) or 60))).isoformat()
            return result
    def send(text):
        from vps_private_runtime import load_config
        from telegram_alerts import call
        cfg=load_config()
        return call(cfg['TELEGRAM_BOT_TOKEN'],'sendMessage',chat_id=cfg['TELEGRAM_CHAT_ID'],text=text)
    return host,metadata,verify,send


def main():
    import msvcrt
    private=ROOT/'exports/private_runtime'
    with (private/'schwab_connection_watch.lock').open('a+b') as handle:
        if handle.tell()==0:handle.write(b'0');handle.flush()
        handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('{"state":"ALREADY_RUNNING"}',flush=True);return 0
        from real_live_storage import RealEncryptedStore
        RealEncryptedStore._owner()
        path=private/'schwab_connection_watch.json'
        document=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        def save(value):
            temporary=path.with_suffix('.tmp')
            with temporary.open('w',encoding='utf-8') as output:
                output.write(json.dumps(value,indent=2));output.flush();os.fsync(output.fileno())
            for attempt in range(5):
                try:temporary.replace(path);return
                except PermissionError:
                    if attempt==4:raise
                    time.sleep(.02)
        host,metadata,verify,send=services()
        watch=ConnectionWatch(document,save=save,host=host,metadata=metadata,opening=OpeningCache(future_opening),
            verify=verify,send=send,clock=lambda:datetime.now(timezone.utc),pid=os.getpid())
        while True:
            try:
                value=watch.cycle()
                if '--once' in sys.argv:
                    print(json.dumps({k:value.get(k) for k in ('checked_at','pid','profiles','next_check_at','last_preflight','last_notice')}),flush=True)
                    return 0
            except Exception:
                # No exception text, token, account or broker body is retained.
                if '--once' in sys.argv:
                    print('{"state":"CHECK_UNAVAILABLE"}',flush=True);return 2
            time.sleep(30)


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception:
        print('{"state":"WATCH_UNAVAILABLE"}',flush=True);raise SystemExit(2)
