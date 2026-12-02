from pydantic import BaseModel


class PermissaoRequest(BaseModel):
    feature: str
    numero: str | None = None  # None = padrão GLOBAL da feature
    limite: int
