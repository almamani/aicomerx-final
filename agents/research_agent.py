import logging
import sqlite3
from typing import Annotated

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from langchain_core.tools import tool
from openai import AsyncOpenAI, OpenAIError
from pydantic import BaseModel, StringConstraints

from rag_procedimiento import buscar
from settings import llm
from state import AgentState, FragmentoProcedimiento, ResearchArtifact
from tools import ConsultaVentasInput, consultar_ventas


logger = logging.getLogger(__name__)
CONSULTA_REVISION = "¿Qué caída mensual activa la revisión comercial prioritaria?"


class ConsultaProcedimientoInput(BaseModel):
    consulta: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


@tool(args_schema=ConsultaProcedimientoInput)
async def buscar_criterio_revision(consulta: str) -> dict | None:
    """Recupera la sección del procedimiento que define la revisión prioritaria."""
    try:
        async with AsyncOpenAI(timeout=15, max_retries=1) as cliente:
            resultados = await buscar(cliente, consulta)
        # Este informe aplica la regla de prioridad de PC-01.3.
        # Si la búsqueda trae otra sección primero, evitamos aplicar una regla ajena.
        if resultados and resultados[0][1]["id"] == "PC-01.3":
            return FragmentoProcedimiento.model_validate(resultados[0][1]).model_dump()
    except (OpenAIError, OSError, ValueError) as error:
        logger.warning("Criterio de revisión no disponible: %s", type(error).__name__)
    return None


RESEARCH_PROMPT = """
Sos un especialista en recuperación de datos comerciales.

Identificá los dos períodos mensuales indicados en la tarea.
El período base es la referencia y el período actual es el que
se compara con esa referencia.

Devolvé ambos períodos usando el esquema solicitado,
con formato YYYY-MM.
"""

selector_periodos = llm.with_structured_output(ConsultaVentasInput)


async def researcher_node(state: AgentState) -> dict:
    print("--- Investigador: consultando ventas ---")

    try:
        instrucciones = state["instrucciones"]

        if not instrucciones.strip():
            raise ValueError(
                "El investigador necesita instrucciones con los dos períodos."
            )

        consulta = await selector_periodos.ainvoke(
            [
                SystemMessage(content=RESEARCH_PROMPT),
                HumanMessage(content=instrucciones),
            ]
        )

        resultado = await consultar_ventas.ainvoke(
            consulta.model_dump()
        )

        evidencia = await buscar_criterio_revision.ainvoke({"consulta": CONSULTA_REVISION})
        investigacion = ResearchArtifact.model_validate(
            {**resultado, "procedimiento_revision": evidencia}
        )

        mensaje = (
            f"Ventas recuperadas para {investigacion.periodo_base} "
            f"y {investigacion.periodo_actual}. "
            f"Registros encontrados: {len(investigacion.ventas)}."
        )

        if investigacion.procedimiento_revision:
            mensaje += f" Criterio comercial: {investigacion.procedimiento_revision.id}."
        else:
            mensaje += " Criterio comercial no disponible."

        return {
            "investigacion": investigacion,
            "analisis": None,
            "errores_validacion": [],
            "messages": [
                AIMessage(content=mensaje, name="investigador")
            ],
        }

    except (ValueError, sqlite3.Error, OSError) as error:
        detalle = f"Investigador: {error}"

        return {
            "investigacion": None,
            "analisis": None,
            "errores_validacion": [detalle],
            "messages": [
                AIMessage(content=detalle, name="investigador")
            ],
        }
