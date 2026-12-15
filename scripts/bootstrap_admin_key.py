"""Gera uma chave administrativa e seu SHA-256 para configuração local."""

import hashlib
import secrets

key = secrets.token_urlsafe(32)
print(f"Chave (guarde em local seguro): {key}")
print(f"ADMIN_API_KEY_HASHES={hashlib.sha256(key.encode()).hexdigest()}")
