#!/bin/sh
# Backup lógico local em arquivo novo, sem credenciais na linha de comando.
set -eu
if [ "$#" -ne 1 ]; then
    echo "Uso: $0 caminho-do-backup.dump" >&2
    exit 2
fi
destination=$1
if [ -e "$destination" ]; then
    echo "Arquivo já existe: $destination" >&2
    exit 1
fi
umask 077
temporary=$(mktemp "${destination}.XXXXXX")
trap 'rm -f "$temporary"' EXIT HUP INT TERM
docker compose exec -T postgres sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$temporary"
# Criação exclusiva impede sobrescrever mesmo se outro processo criar o destino.
ln "$temporary" "$destination"
echo "Backup salvo em $destination"
