from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from remote_anisette import enable


class AnisetteError(Exception):
    pass


def fake_engine(*, newer_mac_active=False, fetch_result=None, fetch_error=None):
    class FakeRemoteAnisette:
        def fetch(self):
            if fetch_error is not None:
                raise fetch_error
            return fetch_result

    def wire_safe_headers(raw, client_info=None):
        result = dict(raw)
        result['X-MMe-Client-Info'] = client_info
        return result

    anisette = SimpleNamespace(
        newer_mac_identity_active=lambda: newer_mac_active,
        NEWER_MAC_CLIENT_INFO='<MacBookPro13,3> <macOS;13.6.7;22G720>',
        NEWER_MAC_USER_AGENT='akd/1.0 CFNetwork/1410.1 Darwin/22.6.0',
        _remote_user_agent=None,
        AnisetteError=AnisetteError,
        _wire_safe_headers=wire_safe_headers,
    )
    anisette_remote = SimpleNamespace(RemoteAnisette=FakeRemoteAnisette)
    return SimpleNamespace(anisette=anisette, anisette_remote=anisette_remote)


class _FakeFetched:
    def __init__(self, headers, client_info, user_agent):
        self.headers = headers
        self.identity = SimpleNamespace(client_info=client_info, user_agent=user_agent)


class EnableTests(unittest.TestCase):
    def test_rejects_without_explicit_consent(self):
        with self.assertRaises(RuntimeError):
            enable(SimpleNamespace(anisette=SimpleNamespace()), consent=False)

    def test_rejects_unsupported_platform(self):
        with patch('sys.platform', 'linux'):
            with self.assertRaises(RuntimeError):
                enable(SimpleNamespace(anisette=SimpleNamespace()), consent=True)

    def test_delegates_to_engine_remote_provider(self):
        # The engine's own anisette_remote.RemoteAnisette persists one device
        # identity on disk across calls, unlike the old hand-rolled provider
        # this module used to carry, which minted a fresh one every time.
        fetched = _FakeFetched({'X-Apple-I-MD': 'abc'}, '<Mac> <AuthKit>', 'akd/test')
        engine = fake_engine(fetch_result=fetched)
        gsa = SimpleNamespace(anisette=SimpleNamespace())
        with patch.dict(sys.modules, {'ipaside_engine': engine}):
            enable(gsa, consent=True)
            result = gsa.anisette.get_headers()
        self.assertEqual(result['X-Apple-I-MD'], 'abc')
        self.assertEqual(result['X-MMe-Client-Info'], '<Mac> <AuthKit>')
        # gsa.py's actual outgoing User-Agent comes from this module variable,
        # not from the returned dict, so it must be kept in sync.
        self.assertEqual(engine.anisette._remote_user_agent, 'akd/test')

    def test_newer_mac_identity_overrides_stale_server_identity(self):
        fetched = _FakeFetched({'X-Apple-I-MD': 'abc'}, '<Mac> stale 10.12.6', 'akd/stale')
        engine = fake_engine(fetch_result=fetched, newer_mac_active=True)
        gsa = SimpleNamespace(anisette=SimpleNamespace())
        with patch.dict(sys.modules, {'ipaside_engine': engine}):
            enable(gsa, consent=True)
            result = gsa.anisette.get_headers()
        self.assertEqual(result['X-MMe-Client-Info'], engine.anisette.NEWER_MAC_CLIENT_INFO)
        self.assertEqual(engine.anisette._remote_user_agent, engine.anisette.NEWER_MAC_USER_AGENT)

    def test_anisette_error_propagates_with_its_own_safe_message(self):
        engine = fake_engine(fetch_error=AnisetteError('safe message for the user'))
        gsa = SimpleNamespace(anisette=SimpleNamespace())
        with patch.dict(sys.modules, {'ipaside_engine': engine}):
            enable(gsa, consent=True)
            with self.assertRaises(AnisetteError) as caught:
                gsa.anisette.get_headers()
        self.assertEqual(str(caught.exception), 'safe message for the user')

    def test_unexpected_error_is_wrapped_without_leaking_details(self):
        engine = fake_engine(fetch_error=ValueError('private-payload'))
        gsa = SimpleNamespace(anisette=SimpleNamespace())
        with patch.dict(sys.modules, {'ipaside_engine': engine}):
            enable(gsa, consent=True)
            with self.assertRaises(RuntimeError) as caught:
                gsa.anisette.get_headers()
        self.assertNotIn('private-payload', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
