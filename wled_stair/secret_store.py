from __future__ import annotations

from typing import Optional

try:
    import keyring
    from keyring.errors import KeyringError
except Exception:  # pragma: no cover - optional dependency at runtime
    keyring = None

    class KeyringError(Exception):
        pass


SERVICE_NAME = "wled-stair"


class SecretStore:
    def __init__(self, service_name: str = SERVICE_NAME):
        self.service_name = service_name
        self.available = keyring is not None

    def get(self, key: str) -> Optional[str]:
        if not self.available:
            return None
        try:
            return keyring.get_password(self.service_name, key)
        except Exception:
            return None

    def set(self, key: str, value: str) -> bool:
        if not self.available:
            return False
        text = value or ""
        try:
            if text:
                keyring.set_password(self.service_name, key, text)
            else:
                # Empty value means remove secret to keep store clean.
                try:
                    keyring.delete_password(self.service_name, key)
                except Exception:
                    pass
            return True
        except (KeyringError, Exception):
            return False

