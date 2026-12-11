"""Opt-in macOS/Windows metadata provider. Never accepts Apple login credentials.

Delegates to ipaside_engine.anisette_remote.RemoteAnisette -- the engine's own
Omnisette v3 client, which is also what it uses by default on every sign-in
attempt. A hand-rolled reimplementation used to live here instead. It minted a
brand-new random device identity on every single call and never persisted it,
unlike the engine's version (which keeps one identity on disk, like SideStore,
Sideloadly and any real device do) -- repeatedly presenting Apple a fresh
"device" looks like abuse and likely made failures worse, not better.
Delegating fixes that by construction instead of patching it piecemeal.
"""
import sys


def enable(gsa, *, consent=False):
    if consent is not True or sys.platform not in ('win32', 'darwin'):
        raise RuntimeError('Remote metadata requires explicit consent for this setup session.')
    from ipaside_engine import anisette, anisette_remote
    provider = anisette_remote.RemoteAnisette()

    def headers():
        try:
            fetched = provider.fetch()
            client_info, user_agent = fetched.identity.client_info, fetched.identity.user_agent
            if anisette.newer_mac_identity_active():
                client_info, user_agent = anisette.NEWER_MAC_CLIENT_INFO, anisette.NEWER_MAC_USER_AGENT
            anisette._remote_user_agent = user_agent
            return anisette._wire_safe_headers(fetched.headers, client_info=client_info)
        except anisette.AnisetteError:
            raise
        except Exception:
            # Third-party and Apple response bodies must never enter UI/logs.
            raise RuntimeError('macOS authentication metadata could not be prepared. No Apple sign-in was attempted by this provider.') from None

    gsa.anisette.get_headers = headers
    return provider
