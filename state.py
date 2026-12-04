from decimal import Decimal
from typing import Literal, NotRequired, TypedDict

from langchain_core.messages import HumanMessage
from langgraph.graph import MessagesState
from pydantic import BaseModel, Field, computed_field

class VentaPeriodo(BaseModel):
    """Ventas de un producto durante un mes."""

    producto: str = Field(min_length=1)
    periodo: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    unidades: int = Field(ge=0)
    importe: Decimal = Field(ge=0)
    fuente: str = Field(min_length=1)


class FragmentoProcedimiento(BaseModel):
    """Evidencia documental recuperada por el Investigador."""

    id: str = Field(pattern=r"^PC-\d+\.\d+$")
    titulo: str = Field(min_length=1)
    texto: str = Field(min_length=1)


class ResearchArtifact(BaseModel):
    """Datos recuperados por el investigador."""

    periodo_base: str = Field(
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    )
    periodo_actual: str = Field(
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    )
    ventas: list[VentaPeriodo] = Field(min_length=1)
    procedimiento_revision: FragmentoProcedimiento | None = None


class ComparacionProducto(BaseModel):
    """Comparación de importes entre dos períodos."""

    producto: str = Field(min_length=1)
    importe_base: Decimal = Field(ge=0)
    importe_actual: Decimal = Field(ge=0)
    diferencia: Decimal
    variacion_porcentual: float | None
    fuentes: list[str] = Field(min_length=1)


class AnalysisArtifact(BaseModel):
    """Resultado del análisis comercial."""

    comparaciones: list[ComparacionProducto] = Field(min_length=1)

    @computed_field
    @property
    def ranking_variacion_porcentual(self) -> list[str]:
        # Ordenamos por el porcentaje informado y usamos el nombre para desempatar.
        porcentajes = [
            (producto.producto, producto.variacion_porcentual)
            for producto in self.comparaciones
            if producto.variacion_porcentual is not None
        ]
        porcentajes.sort(key=lambda dato: (-dato[1], dato[0]))
        return [nombre for nombre, _ in porcentajes]

    @computed_field
    @property
    def productos_con_mayor_crecimiento(self) -> list[str]:
        crecimientos = [
            (producto.producto, producto.variacion_porcentual)
            for producto in self.comparaciones
            if producto.variacion_porcentual is not None
            and producto.variacion_porcentual > 0
        ]
        mayor = max((porcentaje for _, porcentaje in crecimientos), default=None)
        return sorted(nombre for nombre, porcentaje in crecimientos if porcentaje == mayor)


class PeriodosComparados(TypedDict):
    periodo_base: str
    periodo_actual: str


class AgentState(MessagesState):
    """Información compartida por los nodos del grafo."""

    investigacion: ResearchArtifact | None
    analisis: AnalysisArtifact | None

    next_agent: Literal[
        "investigador",
        "analista",
        "sintesis",
        "FINALIZAR",
    ]

    instrucciones: str
    errores_validacion: list[str]
    pasos: int
    informe_final: str
    periodos_anteriores: NotRequired[PeriodosComparados]


def ultimo_pedido(state: AgentState) -> str:
    for mensaje in reversed(state["messages"]):
        if isinstance(mensaje, HumanMessage) and isinstance(mensaje.content, str):
            return mensaje.content
    return ""
