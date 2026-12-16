# Proposta de integração — coleta G1 (não integrada)

Status: **pronta para revisão, não integrada**. Nenhum arquivo em uso foi alterado: `scripts/acquire_study_sample.py`, `tests/`, `app/` e `data/study-g1/` permanecem como estavam. Sem commits e sem requisições ao portal.

Análise de origem: `../g1-diagnostico-erros-500.md`.

## Conteúdo

| Arquivo | Papel | Estado |
|---|---|---|
| `classificacao_falhas.py` | Classificação de falha de download por tipo verificável (`isinstance` das classes de `portal.py`, `status_code` inteiro, senão genérico com orçamento) | Testado |
| `acquire_study_sample_proposta.py` | Cópia do script com o patch aplicado (importa `classificacao_falhas`) | Testado (ver abaixo) |
| `patch_acquire_study_sample.diff` | Diff `scripts/acquire_study_sample.py` → proposta, para aplicar após a coleta | Gerado |
| `substituicao.py` | Função pura de substituição por mesmo ano/mês com `replacement_for`, `superseded_by` e lacunas explícitas | Testado |
| `auditoria_manifesto.py` | Auditoria somente leitura do manifesto | Testado |
| `test_proposta_offline.py` | Testes da classificação e da auditoria | 11 testes |
| `test_persistencia_offline.py` | Bloqueio persistente (inf, gigante, 100 anos, finito exato, 403/429, robots, listagem, retomada, liberação, evidência) | 23 testes |
| `test_reproducao_persistencia_original.py` | Reproduz no script ATUAL os defeitos de robots com inf/gigante e de retomada de bloqueio finito | 4 testes |
| `harness_persistencia.py` | Transporte falso e relógio falso compartilhados pelos testes | não é teste |
| `test_patch_offline.py` | Testes do script patchado com transporte falso | 3 testes |
| `test_substituicao_offline.py` | Testes da substituição | 9 testes |

## Resultados

- `pytest docs/research/g1-500-proposta`: **50 passed** (o teste de persistência em `test_patch_offline.py` foi removido porque o novo contrato o substitui em `test_persistencia_offline.py`).
- `tests/extract/test_study_acquire.py` (7 testes) executado contra a cópia patchada: **7 passed**.
- `tests/extract/test_study_acquire.py` + `tests/collector/test_portal.py` contra o código original: **59 passed**.
- `sha256` de `scripts/acquire_study_sample.py` e `app/modules/collector/portal.py` antes e depois dos testes: inalterados.

## O que o patch muda

1. **Classificação única.** O bloco de `except` do download vira um único caminho, decidido por `classify_download_error`. Para `PortalHTTPError` 5xx: `failed_final`, `http_status`, `attempts=5`, pausa. Para 403/429 e `PortalRateLimited`: `blocked`. `PortalCircuitOpen`: `paused`. Exceção genérica: `failed` e retentável, mas vira `failed_final` na segunda execução com falha (`failed_runs`).
2. **Sem decisão por nome.** A proposta não classifica por nome de classe. Um tipo com nome `PortalHTTPError` e sem `status_code` inteiro é tratado como genérico (teste `test_lookalike_class_name_without_status_is_not_decided_by_name`).
3. **Retry-After persistente.** `PortalRateLimited.persistent` vai para `manifest["circuit_persistent"]`. O cooldown usa `retry_after` já limitado pelo `PortalClient` (finito, até 100 anos). `requested_retry_after` com `inf` não entra no manifesto. Teste: `Retry-After: inf` bloqueia, grava `circuit_persistent: true` e nenhuma execução seguinte toca o portal antes da liberação manual.
4. **Estado de edição.** `_refresh_issue_status` marca a edição como `stored` quando todos os PDFs estão armazenados (hoje ficam 66 `pending` com tudo salvo).
5. **Procedência.** Cada execução acrescenta em `manifest["runs"]` o `sha256` do script em uso e do módulo `portal.py`, com `page_size` e horário.
6. **Preservação de evidência.** Os registros de falha são sempre acrescentados (`failures` nunca é reescrito por aqui). Edições substituídas não são removidas: recebem `superseded_by` e são ignoradas pelo laço de download e pelas verificações de conclusão (`_active_issues`).
7. **Substituição.** `plan_replacements` só planeja se a listagem tiver o mesmo `source_listing_sha256` da seleção. Escolhe o candidato de mesmo ano e mês, fora de `selection_issue_ids`, com menor `sha256(seed|issue_id)`. Grava `replacement_for` no substituto e `replacement_plan` no manifesto. Estrato vazio vira entrada em `gaps`, nunca sorteio de outro mês. Reexecutar não substitui de novo.

## Pendente antes de integrar (não validado)

- **Migração do manifesto atual.** O 077 está em `failed` sem `failed_runs`. Sem migração, a próxima falha dele conta como primeira execução e ele continua retentável uma vez a mais. Proposta: definir `failed_runs = 1` para arquivos com `status: failed` e `last_error` antes da primeira execução com o patch. A migração altera o manifesto, então só deve ser feita pelo coordenador, depois que a coleta ativa terminar.
- **Listagem para substituição.** A listagem completa (2.706 candidatos) não está armazenada. Obtê-la exige uma nova `list_all` (requisições ao portal), aprovada e feita depois da última tentativa. Não foi feita.
- **Relatório e análise com edições substituídas.** `_generate_study_report` e `run_study` tratam `pdf_path` nulo como `not_listed`, fora da análise textual (`app/modules/extract/study.py`, linhas 357–358 e 610). Isso está correto em princípio, mas não foi testado com edições `superseded_by`. Precisa de um teste de ponta a ponta antes da integração.
- **Teste ao vivo de H7** (renovar sessão após 500). Não incluído, por exigir requisição ao portal.
- **Cobertura parcial.** Não há teste de integração específico para uma edição com `superseded_by` no laço de download. A exclusão foi verificada por leitura do código, não por teste.

## Ordem sugerida para integrar

1. Terminar a coleta ativa e conferir que `status` não é mais `running` no manifesto.
2. Fazer a migração de `failed_runs` (coordenador).
3. Aplicar `patch_acquire_study_sample.diff` (ou copiar `acquire_study_sample_proposta.py`), importando `classificacao_falhas` como módulo de `app/` ou `scripts/`.
4. Rodar `pytest docs/research/g1-500-proposta tests/extract/test_study_acquire.py tests/collector/test_portal.py`.
5. Só então decidir a substituição: nova listagem aprovada, `plan_replacements`, depois revisão do resultado antes de gravar.

## Limites

- Nada disso prova a causa do HTTP 500. A proposta torna a classificação e o orçamento corretos e auditáveis, mas não resolve o servidor.
- A amostra segue **não aprovada** e não representativa até a decisão sobre substituição ou perda documentada.

## Bloqueio persistente (`PortalRateLimited.persistent`)

Contrato proposto, validado offline:

- **Não representável** (`inf`, NaN, valor acima de 100 anos): `status: blocked_persistent`, `circuit_persistent: true`, `circuit_retry_after: null`, `circuit_cooldown_seconds: null`. Nenhum `timedelta` é calculado a partir desse valor. Nenhuma execução automática consulta o portal, nem depois de um prazo inventado no manifesto.
- **Finito e representável**: prazo exato (`circuit_retry_after = abertura + Retry-After`), `status: blocked`. Antes do prazo não há tráfego; depois dele a execução retoma. Não há teto de 7 dias nem qualquer outro limite artificial: o único teto é o de `MAX_FINITE_BLOCK_SECONDS` (100 anos), do próprio `portal.py`.
- **Liberação explícita**: `python -m scripts.acquire_study_sample --root <raiz> --release-persistent-block --actor <quem> --reason <motivo>` (na cópia: `acquire_study_sample_proposta.py`). Exige ator e motivo, recusa quando não há bloqueio persistente, grava `block_releases` e preserva `failures` e `blocks`. Não consulta o portal.
- **Evidência**: `blocks` registra cada bloqueio (horário, etapa, status HTTP, Retry-After finito ou `persistent: true`). O corpo da resposta nunca entra no manifesto. `policy_check.robots.retry_after_seconds` passa a ser `null` quando o valor não é representável, porque `inf` gravado como JSON produz `Infinity`, que JSON estrito não aceita (defeito encontrado pelo teste de robots).
- **Defeitos corrigidos em relação ao script atual** (confirmados por `test_reproducao_persistencia_original.py`): `Retry-After: inf` no `robots.txt` levanta `OverflowError` e não grava o manifesto; valor `1e20` no robots causa o mesmo; bloqueio finito de 3600 s nunca retoma depois do prazo, porque o status `blocked` retorna cedo; `inf` no download grava prazo de 100 anos sem marcador de persistência.

### Interface para integração

- `classificacao_falhas.classify_download_error(exc)`: `Outcome.cooldown_seconds` é `None` quando `persistent` é `True`.
- `acquire_study_sample._block_from_retry(manifest, requested, *, http_status, stage) -> bool`: ponto único para robots, listagem e download.
- `acquire_study_sample._set_persistent_block(manifest, *, http_status, stage)` e `_set_circuit_cooldown`, que agora recusa duração não representável com `ValueError`.
- `acquire_study_sample.release_persistent_block(root, *, actor, reason)` e a flag CLI `--release-persistent-block`.
- Redis (`app/modules/collector/request_coordinator.py`): já tem `persistent_key` sem TTL, `open_circuit` que persiste o bloqueio não representável e `release_persistent_block(actor, reason)`. A cópia do script **não usa** o coordenador Redis, então o estado persistente do manifesto e o do Redis são independentes. Antes de integrar, decidir se a liberação do manifesto também deve chamar `release_persistent_block` do coordenador, quando o Redis for usado.

### Testes não executados

- `tests/collector/test_request_coordinator.py`: 7 testes pulados, porque exigem `ARGOS_DOCKER_TESTS=1` (Redis descartável em Docker). Não foram rodados nesta validação.
