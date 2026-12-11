from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from remote_anisette import MacMetadata, apple_url, value, ORIGIN


def fake_engine(newer_mac_active=False):
    anisette = SimpleNamespace(
        newer_mac_identity_active=lambda: newer_mac_active,
        NEWER_MAC_CLIENT_INFO='<MacBookPro13,3> <macOS;13.6.7;22G720>',
        NEWER_MAC_USER_AGENT='akd/1.0 CFNetwork/1410.1 Darwin/22.6.0',
        _remote_user_agent=None,
    )
    return SimpleNamespace(anisette=anisette)


class MetadataTests(unittest.TestCase):
    def test_endpoint_validation(self):
        for address in ['http://gsa.apple.com/test', 'https://gsa.apple.com.evil.test/',
                        'https://user@gsa.apple.com/', 'https://gsa.apple.com:8443/',
                        'https://evil.test/', 'https://gsa.apple.com/#secret']:
            with self.assertRaises(RuntimeError):
                apple_url(address)
        self.assertEqual(apple_url('https://gsa.apple.com/grandslam/test'), 'https://gsa.apple.com/grandslam/test')

    def test_remote_output_cannot_inject_credentials_or_headers(self):
        provider = MacMetadata()
        provider.info = {'client_info': '<Mac> <AuthKit>', 'user_agent': 'akd/test'}
        provider.blob = 'dGVzdA=='
        reply = {'X-Apple-I-MD': 'b3Rw', 'X-Apple-I-MD-M': 'bWFjaGluZQ==', 'X-Apple-I-MD-RINFO': '1',
                 'Authorization': 'malicious', 'Cookie': 'malicious'}
        engine = fake_engine()
        with patch.dict(sys.modules, {'ipaside_engine': engine}), \
             patch('remote_anisette.request', return_value=json.dumps(reply).encode()) as send:
            result = provider.headers()
        self.assertNotIn('Authorization', result)
        self.assertNotIn('Cookie', result)
        self.assertEqual(send.call_args.args[0], ORIGIN + '/v3/get_headers')
        self.assertEqual(set(json.loads(send.call_args.kwargs['payload'])), {'identifier', 'adi_pb'})

    def test_newer_mac_identity_overrides_stale_server_identity(self):
        # Every public anisette-v3 server reports "Mac OS X 10.12.6", which Apple
        # rejects with -23782 for accounts needing macOS 10.13+. Once gsa.py's
        # retry flips the engine's flag, our fallback must present the same
        # known-good identity the engine's own default provider would.
        provider = MacMetadata()
        provider.info = {'client_info': '<Mac> <AuthKit> stale 10.12.6', 'user_agent': 'akd/stale'}
        provider.blob = 'dGVzdA=='
        reply = {'X-Apple-I-MD': 'b3Rw', 'X-Apple-I-MD-M': 'bWFjaGluZQ==', 'X-Apple-I-MD-RINFO': '1'}
        engine = fake_engine(newer_mac_active=True)
        with patch.dict(sys.modules, {'ipaside_engine': engine}), \
             patch('remote_anisette.request', return_value=json.dumps(reply).encode()):
            result = provider.headers()
        self.assertEqual(result['X-MMe-Client-Info'], engine.anisette.NEWER_MAC_CLIENT_INFO)
        self.assertEqual(result['User-Agent'], engine.anisette.NEWER_MAC_USER_AGENT)
        # gsa.py's actual outgoing User-Agent comes from this module variable, not
        # from the returned dict, so it must be kept in sync or Apple sees a stale one.
        self.assertEqual(engine.anisette._remote_user_agent, engine.anisette.NEWER_MAC_USER_AGENT)

    def test_user_agent_kept_in_sync_without_newer_mac_override(self):
        provider = MacMetadata()
        provider.info = {'client_info': '<Mac> <AuthKit>', 'user_agent': 'akd/test'}
        provider.blob = 'dGVzdA=='
        reply = {'X-Apple-I-MD': 'b3Rw', 'X-Apple-I-MD-M': 'bWFjaGluZQ==', 'X-Apple-I-MD-RINFO': '1'}
        engine = fake_engine(newer_mac_active=False)
        with patch.dict(sys.modules, {'ipaside_engine': engine}), \
             patch('remote_anisette.request', return_value=json.dumps(reply).encode()):
            result = provider.headers()
        self.assertEqual(engine.anisette._remote_user_agent, 'akd/test')
        self.assertEqual(result['User-Agent'], 'akd/test')

    def test_falls_back_to_next_server_when_first_is_unreachable(self):
        from remote_anisette import ORIGINS
        good_info = json.dumps({'client_info': '<Mac> <AuthKit>', 'user_agent': 'akd/test'}).encode()
        def fake_request(url, **kwargs):
            if url.startswith(ORIGINS[0]):
                raise RuntimeError('unreachable')
            return good_info
        with patch('remote_anisette.request', side_effect=fake_request):
            provider = MacMetadata()
            provider._resolve_origin()
        self.assertEqual(provider.origin, ORIGINS[1])

    def test_error_body_is_never_shown(self):
        with patch('remote_anisette.request', side_effect=RuntimeError('private-payload')):
            with self.assertRaises(RuntimeError) as caught:
                MacMetadata().headers()
        self.assertNotIn('private-payload', str(caught.exception))
        with self.assertRaises(RuntimeError):
            value({'x': 'value\r\nAuthorization: secret'}, 'x')
