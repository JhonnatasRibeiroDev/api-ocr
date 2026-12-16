from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class Scope(StrEnum):
    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_WRITE = "documents:write"
    JOBS_READ = "jobs:read"
    API_KEYS_MANAGE = "api_keys:manage"
    ADMIN = "admin"


# O que uma API Key pode receber. Gerenciar chaves e administrar usuários exigem login de pessoa:
# uma chave vazada não consegue criar outras chaves nem usuários.
API_KEY_SCOPES = frozenset({Scope.DOCUMENTS_READ, Scope.DOCUMENTS_WRITE, Scope.JOBS_READ})
