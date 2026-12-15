# ADR-0008: Ruff no lugar de black, isort e flake8

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md), [../12-testes-e-qualidade.md](../12-testes-e-qualidade.md)

## Contexto

- [FATO] O template usa `black` 23.x, `isort` 5.x (perfil black) e `flake8` 6.x, mais `mypy` e `pre-commit`, orquestrados por `scripts/quality.py` (chamadas `poetry run ...`). Não há `.pre-commit-config.yaml` nem `.github/workflows` no repositório.
- [FATO] `line-length = 88` no black e no isort; `target-version = py311`; mypy com `disallow_untyped_defs = true`.
- O BRIEF §3 deixa a decisão em aberto: "decidir: ruff substitui flake8/isort/black? ADR".
- Três ferramentas significam três configurações, três versões e mais tempo no CI e no pre-commit.

## Decisão

[PROPOSTA]

1. **Ruff** substitui black (via `ruff format`), isort (regras `I`) e flake8 (`ruff check`). Um único `[tool.ruff]` no `pyproject.toml`.
2. **mypy permanece** (ruff não faz checagem de tipos). Considerar `pyright` apenas se o mypy se mostrar lento ou inconsistente.
3. `line-length = 88` (igual ao template, reduz churn no diff de formatação). Aspas duplas, estilo compatível com black.
4. Versão alvo: `target-version = "py312"` (piso de execução Python 3.11, como no BRIEF; testar 3.11 e 3.12 no CI).
5. Regras iniciais: `E, F, W, I, B, UP, SIM, S, C4, RUF` mais um subconjunto de `PL` (`PLE`, `PLW`, `PLR0913` relaxado). Ignorados com justificativa: `S101` em `tests/`, `B008` para `Depends(...)` do FastAPI (ou configurar `extend-immutable-calls`), `E501` delegado ao formatter.
6. `exclude`: `alembic/versions/` (migrações autogeradas não passam por lint de estilo; `S` e `E` desativados), diretórios de fixtures/golden files.
7. **Pre-commit:** hooks `ruff-check --fix`, `ruff-format`, `mypy` (escopo `app`), checagem de arquivos grandes, fim de linha e `detect-secrets` ou `gitleaks`.
8. **CI:** `ruff check .` e `ruff format --check .` como etapas separadas e rápidas, antes de mypy e testes.
9. **Migração:** um commit isolado "style: migrar para ruff" que roda `ruff format` e `ruff check --fix` no repositório inteiro, acompanhado de entrada em `.git-blame-ignore-revs`. Remover `black`, `isort`, `flake8` do `pyproject.toml` e de `scripts/quality.py`.
10. Imports: `known-first-party = ["app"]`; ordem isort compatível com a regra `I`.

## Consequências

### Positivas
- Uma ferramenta, uma configuração, ordens de grandeza mais rápida (relevante no pre-commit e no CI).
- Menos dependências de desenvolvimento e menos divergência entre pre-commit e CI.
- Regras de segurança básicas (`S`, bandit) e de modernização (`UP`) sem plugins adicionais.

### Negativas e riscos
- Pequenas diferenças de formatação entre `ruff format` e black (poucos casos); o commit de migração absorve.
- Cobertura de regras do flake8 e plugins não é 100% (alguns plugins sem equivalente); aceitável.
- Regras novas de ruff podem gerar ruído em upgrades; fixar a versão e atualizar de forma controlada.

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Manter black + isort + flake8 | Três ferramentas, mais lentas e configuração duplicada; sem ganho. |
| Black + ruff (só lint) | Ainda duas ferramentas para estilo; `ruff format` é suficiente. |
| pylint | Lento e verboso; cobre pouco além do que ruff e mypy já cobrem. |
| Apenas mypy e formatador do editor | Sem imposição no CI. |

## Questões em aberto

- Rigor do mypy: `strict` completo desde o início ou por módulo (começar `strict` em `modules/*` e `core`)? Proposta: por módulo.
- Adotar `pyright` em paralelo na F3 (melhor suporte a SQLAlchemy 2.0 tipado)?
