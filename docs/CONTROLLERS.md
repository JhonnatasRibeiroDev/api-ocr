# Controllers

Os controllers HTTP ficam em `app/api/v1/controllers`, recebem parâmetros e dependências e chamam serviços síncronos. Use `response_model` tipado com os envelopes de `app/schemas/envelope.py`. A camada de serviço aplica regras; repositórios consultam o banco. O contrato público planejado está em [06-api-contrato.md](06-api-contrato.md).

`GET /api/v1/sources/status` é a primeira fatia implementada. `/api/v1/health` e `/api/v1/health/ready` estão temporariamente na fábrica de aplicação. As rotas administrativas futuras devem usar `require_admin`; por padrão, sem hashes configurados, o acesso é negado.
