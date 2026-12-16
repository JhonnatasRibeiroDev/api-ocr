# Fixtures

- `documents/diario-assembleia-pi-2014-03-21.pdf`: Diário da Assembleia do Piauí (documento público),
  3 páginas. Página 1 é digital; páginas 2 e 3 trazem extratos escaneados embutidos como imagem.
  É um caso MIXED real (ver `docs/adr/0008-dataset-e-gabarito.md`).

Os demais arquivos dos testes (PDFs mínimos, PDF criptografado, bombas de imagem) são gerados em
`tests/factories.py`, para não versionar binários e para o teste mostrar exatamente o que
tem de especial em cada entrada.
