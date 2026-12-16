# 0003. `uv` com lockfile e Python 3.12 (provisório)

**Status:** aceita, com a versão do Python **provisória** até a Fase 0 fechar a matriz de versões

## Contexto

O plano pede versões fixadas e builds reproduzíveis. As dependências de OCR (PaddlePaddle, Docling,
PyTorch) costumam ser as mais restritivas quanto à versão do Python.

## Decisão

- **uv** gerencia dependências. `uv.lock` é versionado e as imagens Docker instalam com
  `uv sync --frozen`: o build falha se `pyproject.toml` e o lock divergirem. O CI roda
  `uv lock --check`.
- **Python 3.12** (`requires-python = ">=3.12,<3.13"`), que é o que existe no host de
  desenvolvimento e na imagem `python:3.12-slim`.
- Dependências de runtime ficam separadas de `dev`. Motores OCR e Docling entrarão em um grupo
  próprio, instalado só na imagem do worker.

## Consequências

- Python 3.12 **não foi validado** contra PaddleOCR, RapidOCR e Docling. Se o spike da Fase 0 mostrar
  incompatibilidade, a versão muda aqui, no `Dockerfile*` e no CI.
- Um erro que a imagem de runtime expôs: `celery[redis]` precisa do extra `redis`, senão o
  `kombu` falha por falta de `packaging`. No ambiente de desenvolvimento ele existia
  por dependência transitiva de `pytest`, o que escondia o problema. Por isso o build das imagens
  faz parte do CI.
