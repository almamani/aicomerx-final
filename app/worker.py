import asyncio
import logging

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.redis.aio import AsyncRedisSaver

from app.jobs import QUEUE, ahora, conectar, guardar, leer, redis_url
from app.observability import configurar_phoenix
from graph import workflow


logger = logging.getLogger(__name__)


async def generar_informe(grafo_ventas, pedido, thread_id):
    estado = await grafo_ventas.ainvoke(
        {
            # Los mensajes se acumulan. Los resultados y el contador se reinician por tarea.
            "messages": [HumanMessage(content=pedido)],
            "investigacion": None,
            "analisis": None,
            "next_agent": "investigador",
            "instrucciones": "",
            "errores_validacion": [],
            "pasos": 0,
            "informe_final": "",
        },
        config={
            "recursion_limit": 30,
            "configurable": {"thread_id": thread_id},
        },
    )
    informe = estado.get("informe_final", "").strip()
    # El grafo también puede detenerse al agotar los intentos de revisión.
    if (
        estado.get("next_agent") != "FINALIZAR"
        or estado.get("errores_validacion")
        or not estado.get("investigacion")
        or not estado.get("analisis")
        or not informe
        or informe.startswith("Proceso cerrado sin informe.")
    ):
        raise ValueError("El grafo terminó sin un informe validado")
    return informe


async def procesar(redis, grafo_ventas, job_id):
    job = await leer(redis, job_id)
    if job is None or job["status"] != "PENDING":
        return

    thread_id = job.get("thread_id") or job_id
    logger.info("Procesando job_id=%s thread_id=%s", job_id, thread_id)
    job.update(status="RUNNING", started_at=ahora())
    await guardar(redis, job)

    try:
        async with asyncio.timeout(180):
            informe = await generar_informe(grafo_ventas, job["pedido"], thread_id)
        job.update(status="DONE", result=informe)
    except Exception:
        logger.exception("Error al procesar el trabajo %s", job_id)
        job.update(status="FAILED", error="No se pudo completar el informe de ventas.")

    job["finished_at"] = ahora()
    await guardar(redis, job)
    logger.info("%s: %s", job_id, job["status"])


async def main():
    async with (
        conectar() as redis,
        AsyncRedisSaver.from_conn_string(redis_url()) as guardador,
    ):
        await redis.ping()
        await guardador.asetup()
        grafo_ventas = workflow.compile(checkpointer=guardador)
        logger.info("Worker de ventas listo")

        while True:
            item = await redis.blpop(QUEUE, timeout=1)
            if item is not None:
                await procesar(redis, grafo_ventas, item[1])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    proveedor = configurar_phoenix()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker detenido")
    finally:
        proveedor.shutdown()
