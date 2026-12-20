"""Shared clients, storage and account access for one server process."""

from .core.google import GoogleClient
from .core.service import HealthService
from .core.store import Store


class Runtime:
    def __init__(self, settings, store=None, google=None):
        self.settings = settings
        self.store = store or Store(settings.database)
        self.google = google or GoogleClient()
        self.service = HealthService(settings, self.store, self.google)
        self.oauth = None
        if settings.auth_mode == "oauth":
            from health_hub.auth.oauth import OAuthProvider
            from health_hub.auth.oauth_store import OAuthStore
            from health_hub.auth.vault import TokenVault

            repository = OAuthStore(
                self.store,
                TokenVault(settings.token_key_file),
                settings.client_id,
                settings.client_secret,
            )
            self.oauth = OAuthProvider(settings, repository, self.google.http)
