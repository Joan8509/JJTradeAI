"""No network: shared request budget, retained Retry-After, no token caching."""
from io import BytesIO
from urllib.error import HTTPError
from contextlib import closing
import json
from unittest import TestCase
from unittest.mock import Mock,patch
from schwab_connection import SchwabTransport,SchwabError
import schwab_transport_pool as pool


class SharedDataTransportTests(TestCase):
    def setUp(self):
        self.saved=pool._transports.copy();pool._transports.clear()
        self.addCleanup(self.restore)
    def restore(self):pool._transports.clear();pool._transports.update(self.saved)

    def test_new_clients_of_same_app_share_transport_but_other_app_is_separate(self):
        factory=Mock(side_effect=lambda:Mock(spec=SchwabTransport))
        with patch.object(pool,'SchwabTransport',factory):
            a=pool.shared_data_transport('SYNTHETIC_DATA_A')
            self.assertIs(a,pool.shared_data_transport('SYNTHETIC_DATA_A'))
            self.assertIsNot(a,pool.shared_data_transport('SYNTHETIC_DATA_B'))
        self.assertEqual(factory.call_count,2)

    def test_new_client_cannot_reset_existing_retry_after(self):
        moment=[0.];sleeps=[];opener=Mock()
        def sleep(seconds):sleeps.append(seconds);moment[0]+=seconds
        transport=SchwabTransport(opener=opener,clock=lambda:moment[0],sleeper=sleep)
        opener.open.side_effect=HTTPError('https://api.example.test',429,'SYNTHETIC',{'Retry-After':'17'},BytesIO(b'{}'))
        with patch.object(pool,'SchwabTransport',return_value=transport):
            a=pool.shared_data_transport('SYNTHETIC_A')
            with self.assertRaises(SchwabError):a.request('GET','/marketdata/v1/quotes')
            b=pool.shared_data_transport('SYNTHETIC_A')
            self.assertEqual(b.next_request,17)
            with self.assertRaisesRegex(SchwabError,'BACKGROUND_REQUEST_DEFERRED'):
                b.request('GET','/marketdata/v1/chains',background=True)
            self.assertFalse(sleeps);self.assertEqual(opener.open.call_count,1)

    def test_factory_reloads_private_profile_without_caching_oauth_token_or_store(self):
        from manual_trade_service import owner_market_data
        def store():
            obj=Mock();obj.load.return_value=dict(api_product='MARKET_DATA_ONLY',real_orders_enabled=False,
                oauth_config=dict(client_id='SYNTHETIC_DATA',client_secret='test',callback_url='https://example.test/cb'))
            return obj
        with patch('manual_trade_service.EncryptedSchwabStore',side_effect=store):
            first=owner_market_data();second=owner_market_data()
        self.assertIs(first.client.transport,second.client.transport)
        self.assertIsNot(first.client.oauth,second.client.oauth)
        self.assertIsNot(first.client.oauth.store,second.client.oauth.store)
        self.assertNotIn('SYNTHETIC_DATA',repr(tuple(pool._transports)))

    def test_fixed_pool_size_does_not_cache_profiles_or_responses(self):
        with patch.object(pool,'SchwabTransport',side_effect=lambda:Mock(spec=SchwabTransport)):
            for n in range(30):pool.shared_data_transport('SYNTHETIC_'+str(n))
        self.assertEqual(len(pool._transports),8)
        self.assertTrue(all(isinstance(key,bytes) and len(key)==32 for key in pool._transports))
