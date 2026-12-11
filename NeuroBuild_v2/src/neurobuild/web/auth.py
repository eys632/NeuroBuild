"""Single-operator password and signed HttpOnly session. No URL credentials."""

from hashlib import pbkdf2_hmac, sha256
import hmac
import json
import os
from pathlib import Path
import secrets
import stat
import time


COOKIE = "neurobuild_session"
SESSION_SECONDS = 12 * 60 * 60


class OperatorAuth:
    def __init__(self, secret, password_salt, password_hash):
        self.secret = secret
        self.password_salt, self.password_hash = password_salt, password_hash
        self.failures = []

    @classmethod
    def from_password(cls, password):
        salt = secrets.token_bytes(16)
        return cls(secrets.token_bytes(32), salt, pbkdf2_hmac("sha256", password.encode(), salt, 600000))

    @classmethod
    def load(cls, path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError("Operator config must be an owned mode-0600 regular file")
            with os.fdopen(fd, "r", closefd=False) as stream:
                value = json.load(stream)
            return cls(bytes.fromhex(value["session_secret"]), bytes.fromhex(value["password_salt"]),
                       bytes.fromhex(value["password_hash"]))
        finally:
            os.close(fd)

    def export(self):
        return {"session_secret": self.secret.hex(), "password_salt": self.password_salt.hex(),
                "password_hash": self.password_hash.hex()}

    def password_valid(self, password):
        now = time.monotonic()
        self.failures = [stamp for stamp in self.failures if stamp > now - 60]
        if len(self.failures) >= 10:
            return False
        good = hmac.compare_digest(pbkdf2_hmac("sha256", password.encode(), self.password_salt, 600000), self.password_hash)
        if not good:
            self.failures.append(now)
        return good

    def _signature(self, text):
        return hmac.new(self.secret, text.encode(), sha256).hexdigest()

    def issue(self):
        value = f"{int(time.time())}.{secrets.token_hex(24)}"
        return value + "." + self._signature("session:" + value)

    def valid(self, token):
        if not isinstance(token, str) or len(token) > 160:
            return False
        try:
            issued, nonce, signature = token.split(".")
            age = time.time() - int(issued)
            return (0 <= age < SESSION_SECONDS and len(nonce) == 48 and
                    hmac.compare_digest(signature, self._signature("session:" + issued + "." + nonce)))
        except (ValueError, OverflowError):
            return False

    def csrf(self, token):
        return self._signature("csrf:" + token)
