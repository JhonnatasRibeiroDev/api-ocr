#!/usr/bin/env bash
# Cria .env a partir de .env.example com segredos aleatórios.
# Se o .env já existe, NÃO altera nenhum valor: só acrescenta variáveis novas que ainda faltam
# (por exemplo, depois de atualizar o repositório). Trocar a senha do Postgres num volume já
# criado impediria o banco de abrir.
set -euo pipefail
cd "$(dirname "$0")/.."

gen() { openssl rand -hex 24; }

if [[ -f .env ]]; then
  added=0
  while IFS= read -r line; do
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)= ]] || continue
    key="${BASH_REMATCH[1]}"
    grep -q "^${key}=" .env && continue
    [[ "$key" == "JWT_SECRET" ]] && line="JWT_SECRET=$(openssl rand -hex 32)"
    printf '%s\n' "$line" >> .env
    added=$((added + 1))
    echo "  + $key"
  done < .env.example
  echo ".env já existe; $added variável(is) nova(s) adicionada(s)."
  exit 0
fi

umask 077
sed \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(gen)|" \
  -e "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=$(gen)|" \
  -e "s|^JWT_SECRET=.*|JWT_SECRET=$(openssl rand -hex 32)|" \
  .env.example > .env
echo ".env criado com segredos aleatórios (permissão 600)."
