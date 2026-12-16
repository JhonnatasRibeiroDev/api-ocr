#!/bin/sh
# Cria um banco novo; nunca sobrescreve banco existente.
set -eu
if [ "$#" -ne 2 ]; then
    echo "Uso: $0 arquivo.dump nome-do-novo-banco" >&2
    exit 2
fi
backup=$1
target=$2
case "$target" in
    ''|*[!a-z0-9_]*|[0-9]*) echo "Nome de banco inválido; use letras minúsculas, números e underscore" >&2; exit 2 ;;
esac
[ -f "$backup" ] || { echo "Backup não encontrado" >&2; exit 1; }
docker compose exec -T postgres sh -c 'exec createdb -U "$POSTGRES_USER" "$1"' sh "$target"
if ! docker compose exec -T postgres sh -c 'exec pg_restore -U "$POSTGRES_USER" --exit-on-error --no-owner -d "$1"' sh "$target" < "$backup"; then
    echo "Restauração falhou; o banco novo $target foi preservado para diagnóstico." >&2
    exit 1
fi
echo "Backup restaurado no novo banco $target"
