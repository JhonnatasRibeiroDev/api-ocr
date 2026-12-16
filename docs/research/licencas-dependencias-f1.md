# Auditoria técnica de licenças de dependências F1

**Escopo:** inspeção offline do `poetry.lock`, `requirements.txt`, metadados e arquivos de licença instalados em `.venv`, e configuração atual da CI. Executada em 2026-12-15; não houve acesso à rede, alteração de dependências ou interpretação jurídica conclusiva. Os hashes abaixo identificam os arquivos locais examinados; o lock contém hashes de artefatos de distribuição.

**Método reproduzível:** conferir versões/dependências em `poetry.lock` e `requirements.txt`; ler os campos `License`, `License-Expression`, classificadores e `License-File` de cada distribuição instalada; calcular SHA-256 dos arquivos LICENSE; executar `.venv/bin/python -m piplicenses --from=mixed --format=json` e `.venv/bin/python scripts/check_licenses.py`. O comando de verificação local terminou com `Licenças verificadas: 104 pacotes, sem AGPL.`

As distribuições inspecionadas estão sob `.venv/lib/python3.12/site-packages/<nome>-<versão>.dist-info/`; a biblioteca PDFium está em `.venv/lib/python3.12/site-packages/pypdfium2_raw/libpdfium.so`.

## Resultado por dependência

| Pacote/runtime | Versão instalada e fixada | Declaração de metadados | Evidência instalada | `pip-licenses --from=mixed` |
|---|---|---|---|---|
| `pypdfium2` | 5.15.2 | `METADATA`: `BSD-3-Clause, Apache-2.0, dependency licenses`; sem `License-Expression` | Lista 37 arquivos `License-File` no `METADATA`; ver inventário PDFium abaixo | `BSD-3-Clause, Apache-2.0, dependency licenses` |
| PDFium bundled | 159.0.8149.0, origem `sourcebuild-toolchained` | Versão lida de `pypdfium2_raw/version.json` instalado; não é pacote Python separado no lock | `libpdfium.so` local, SHA-256 `c76dc0f7839644bfa7c3e3107a6068df714e339c861bb7d4519907b821d427f9` | Agregado em `pypdfium2` |
| `pdfplumber` | 0.11.11 | `METADATA` não contém `License` nem `License-Expression`; contém classificador `License :: OSI Approved :: MIT License` | `dist-info/licenses/LICENSE.txt` identifica “The MIT License (MIT)”, copyright 2015, Jeremy Singer-Vine; SHA-256 `0d48994da4d1321e395b5e64a724ed4dec63fb96b88ac5b88fc014771e690821` | `MIT License` |
| `pdfminer.six` | 20260107 | `License-Expression: MIT` | `dist-info/licenses/LICENSE`; SHA-256 `f01e5d699a33766b5caf4a5099f2856aba4f3f75ea1df05dc0572b34b4bea8f2` | `MIT` |
| `psycopg` | 3.3.10 | `License-Expression: LGPL-3.0-only` | `dist-info/licenses/LICENSE.txt` começa com GNU Lesser General Public License, Version 3, 29 June 2007; SHA-256 `e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118` | `LGPL-3.0-only` |
| `psycopg-binary` | 3.3.10 | `License-Expression: LGPL-3.0-only` | Mesmo conteúdo/hash de `LICENSE.txt` acima no `dist-info` binary | `LGPL-3.0-only` |
| `Pillow` (transitiva de pdfplumber) | 13.0.0 | `License-Expression: MIT-CMU`; `License` ausente | `dist-info/licenses/LICENSE`; SHA-256 `dda12a98c1979cf3d94df1cff45d27a4cb3f04a60c76f76902ac54cac03ec0ce` | Declarada MIT-CMU na auditoria anterior do benchmark |

**Dependências do lock:** `pdfplumber` depende de `pdfminer.six`, Pillow e pypdfium2 (`poetry.lock:1968–1983`). O grupo runtime pede `psycopg[binary]` (`pyproject.toml:19`), resolvido como `psycopg` e `psycopg-binary`; o export inclui ambos (`requirements.txt:33–34`).

## Evidências do lock e artefatos

O lock fixa versões e hashes, mas os blocos dos cinco pacotes principais não trazem campo `license`; essa informação foi conferida nos metadados/arquivos instalados. Referências dos artefatos no lock:

- `pdfminer.six==20260107`: wheel SHA-256 `366585ba97e80dffa8f00cebe303d2f381884d8637af4ce422f1df3ef38111a9` (`poetry.lock:1949–1959`); requisito exportado em `requirements.txt:28`.
- `pdfplumber==0.11.11`: wheel SHA-256 `81fd7c493ac69a0645a68da49320e4e2cace05d99824439accc7b5b3d955f3bc` (`poetry.lock:1968–1977`); requisito em `requirements.txt:29`.
- `psycopg==3.3.10`: wheel SHA-256 `a0c6910e905c0bf28ece8a5c6374ecacdb21c32938dc376090add4b59b433440` (`poetry.lock:2275–2293`). Para CPython 3.12 manylinux x86-64, `psycopg-binary==3.3.10` usa wheel SHA-256 `65e34b4ed6435022128c8a070ef8ae3476590ba7be4b6a4c418189791a90a8f8` (`poetry.lock:2300–2334`). Requisitos em `requirements.txt:33–34`.
- `pypdfium2==5.15.2`: wheel manylinux x86-64 SHA-256 `dc31aea5b0fb9fefc9b537a65f4113980b2c40798445736a7e6565bc85161e37` (`poetry.lock:2635–2665`); requisito em `requirements.txt:39`.
- O `version.json` instalado junto do `pypdfium2_raw` tem SHA-256 `fa78837f0fb976e9578f67005909286c8adbff3080661485457821ce3a4f81c3` e declara `159.0.8149.0`, origem `sourcebuild-toolchained`.

## pypdfium2 e PDFium: arquivos de licença incluídos

O campo agregado de `pypdfium2` não expressa uma licença única para todos os componentes. O `dist-info/METADATA` lista 37 arquivos `License-File`, sob `licenses/LICENSES/` e `licenses/BUILD_LICENSES/`; os arquivos Apache-2.0, BSD-3-Clause e CC-BY-4.0 estão presentes nesse inventário. A presença de um aviso não atribui por si só a licença ao código Python principal. Para o engine, `BUILD_LICENSES/pdfium.txt` (SHA-256 `6aed20af4e54f0213331890ca677eb4a2dcd199ad1f8c8bd35e878e0c91a0233`) traz aviso de copyright PDFium Authors e texto de redistribuição BSD de três condições, além de referência `#include` ao texto Apache compartilhado. `BUILD_LICENSES/pdfium-binaries.txt` (SHA-256 `18f922f766364a25a6327e7b1b8287d7c36cf8bbea80767d014fb453e2fe4a50`) traz aviso 2014–2026 de Benoit Blanchon, texto MIT e indicação de software de terceiros.

Entre os outros avisos instalados constam Apache/LLVM, ICU/Unicode, FreeType, HarfBuzz, libjpeg-turbo, libpng, libtiff, zlib, Boost e GCC runtime exception; a presença e conteúdo são observáveis nos arquivos `BUILD_LICENSES/*` do wheel instalado. O pacote agrega licenças de fontes/builds/variantes distintas; esta inspeção **não** determina quais componentes estão estaticamente ligados à biblioteca local nem substitui inventário específico do artefato entregue em produção. Para identificar o engine local, `pypdfium2_raw/version.json` informa `sourcebuild-toolchained`; o `.so` foi identificado e hasheado acima.

## UNKNOWN, LGPL e alcance da CI

- A auditoria anterior em `docs/research/benchmark-pdf-parcial.md` anotou `UNKNOWN` para pdfplumber. Nesta instalação, os campos `License` e `License-Expression` do `METADATA` continuam ausentes, mas há classificador MIT e `LICENSE.txt` MIT; a execução local de `pip-licenses --from=mixed --format=json` reportou `MIT License`. Assim, “UNKNOWN” descreve lacuna de campo/metadado ou resultado de outra forma de consulta, não ausência do arquivo de licença instalado. A origem exata da divergência entre a auditoria anterior e a execução atual não está preservada aqui.
- O `LGPL-3.0-only` é declarado em metadados e arquivo nos dois pacotes psycopg instalados. A CI atual não tem filtro que falhe por LGPL.
- `.github/workflows/ci.yml:41–42` executa `pip-audit -r requirements.txt` e depois `scripts/check_licenses.py`. O primeiro verifica avisos de vulnerabilidades dos requisitos; a política de licença está no segundo.
- `scripts/check_licenses.py:7–23` chama `piplicenses --from=mixed --format=json` e bloqueia somente se a string agregada contiver `agpl` ou `affero`. Não há condição de bloqueio para `LGPL`, `UNKNOWN`, ausência de `License-Expression`, nem para outras licenças não AGPL. A execução local do próprio script terminou com `Licenças verificadas: 104 pacotes, sem AGPL.` Portanto, a aprovação nessa etapa verifica apenas essa regra estreita; não é um atestado geral de compatibilidade/licenças.

## Incertezas e acompanhamento

- `poetry.lock` e `requirements.txt` identificam os artefatos e as versões, mas não carregam a declaração de licença por pacote nos blocos examinados; manter a correlação com arquivos METADATA/LICENSE e revisar quando houver atualização.
- Para pdfplumber, registrar a divergência de campos vazios versus classificador/arquivo MIT, inclusive porque a auditoria anterior informou `UNKNOWN` e a consulta `--from=mixed` atual resolveu `MIT License`.
- Para pypdfium2, manter os avisos de terceiros vinculados ao artefato/versão e validar o conjunto específico da arquitetura/build distribuída; o rótulo agregado não detalha o vínculo binário de cada componente.
- Para psycopg, a licença declarada LGPL-3.0-only não é avaliada pela regra de bloqueio atual. Eventual decisão de política ou análise jurídica fica fora deste inventário técnico.

Este relatório registra o que foi declarado e instalado. Não conclui sobre obrigações legais, compatibilidade de distribuição ou risco jurídico.
