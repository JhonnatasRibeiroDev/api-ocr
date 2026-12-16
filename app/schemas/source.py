from datetime import date, datetime

from pydantic import BaseModel, Field


class Coverage(BaseModel):
    issues_total: int = Field(
        description="Número de linhas GazetteIssue conhecidas, incluindo dup_seq como edições distintas."
    )
    issues_with_file: int = Field(
        description="Edições com ao menos um documento current e verified; vários arquivos contam uma vez."
    )
    issues_no_file: int = Field(
        description="Edições cujo estado persistido é no_file, conforme ausência observada no portal."
    )


class SourceStatusOut(BaseModel):
    source_code: str
    listing_url: str | None
    last_run_status: str | None
    last_success_at: datetime | None = Field(
        description="Data da execução mais recente com status succeeded; null sem sucesso registrado."
    )
    last_attempt_at: datetime | None = Field(
        description="Início (ou criação) da tentativa mais recente, independente do resultado."
    )
    latest_issue_date: date | None = Field(
        default=None,
        description="Maior publication_date entre as edições persistidas; null quando nenhuma foi descoberta.",
    )
    lag_seconds: int | None = Field(
        default=None,
        description=(
            "Diferença em segundos entre a data UTC atual e latest_issue_date, em dias-calendário "
            "completos (86400 s por dia), limitada a zero para datas futuras; null sem edições."
        ),
    )
    coverage: Coverage | None = Field(
        default=None,
        description="null quando nenhuma edição foi descoberta; ausência de coleta não representa acervo vazio.",
    )
    error_summary: str | None = Field(
        default=None,
        description="Resumo sanitizado se disponível; nunca inclui erro bruto ou credenciais.",
    )
