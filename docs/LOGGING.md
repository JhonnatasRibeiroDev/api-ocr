# Logging

A aplicação configura structlog para produzir eventos JSON. Cada requisição recebe um `X-Trace-ID` gerado pelo servidor; os logs registram método, caminho, status e tempo. Cabeçalhos, query strings e corpo não são registrados, evitando a exposição acidental de credenciais e dados pessoais. Exceções inesperadas registram apenas o tipo e o identificador de rastreio.

Esta é a base da Fase 0; métricas e políticas operacionais adicionais estão em [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md).
