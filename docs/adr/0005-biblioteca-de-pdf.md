# 0005. Biblioteca de PDF: pypdfium2 (PyMuPDF descartado)

**Status:** aceita (Fase 2). Resolve a decisão em aberto nº 1 da Fase 0.

## Contexto

Precisamos de três coisas de uma biblioteca de PDF: contar páginas e medir seus tamanhos (validação
no upload), renderizar páginas em imagem para o OCR (300 DPI) e extrair texto nativo com
coordenadas (Fase 3).

O PyMuPDF é a opção mais cômoda, mas é licenciado sob **AGPL-3.0 ou licença comercial da Artifex**
(verificado nos metadados do PyPI). Esta plataforma é, por requisito, um **serviço de rede** consumido
por aplicações externas. A cláusula de rede da AGPL (§13) obrigaria a oferecer o código-fonte do
serviço combinado a quem o usa pela rede, ou a comprar a licença comercial.

## Decisão

- **pypdfium2** (BSD-3-Clause / Apache-2.0, sobre o PDFium) para contar páginas, medir páginas,
  renderizar e extrair texto com caixas delimitadoras.
- **pypdf** (BSD-3-Clause) só se, na Fase 3, faltar algo que o pdfium não dê (metadados, por exemplo).
- **PyMuPDF não entra** em nenhuma dependência, direta ou opcional.
- O Docling (Fase 5) usa o próprio backend de PDF; a compatibilidade com o pypdfium2 será conferida
  no spike da Fase 0.

## Consequências

- O pypdfium2 entrega caracteres e caixas, não blocos/linhas prontos como o PyMuPDF: agrupar em
  linhas e blocos é trabalho nosso na Fase 3.
- Se o benchmark da Fase 8 mostrar que a extração nativa fica abaixo do necessário, reavaliar com
  números e, se for o caso, com a licença comercial. A decisão não deve ser revertida por conforto.
- O PDFium é código nativo parseando entrada não confiável: um PDF malicioso pode derrubar o
  processo. Por isso a validação no upload roda num subprocesso com limites (ver ADR 0006).
