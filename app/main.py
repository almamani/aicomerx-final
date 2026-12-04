from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from redis.exceptions import RedisError

from app.jobs import ahora, conectar, encolar, leer


class TaskRequest(BaseModel):
    pedido: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    thread_id: UUID | None = Field(
        default=None,
        description="Identificador de la conversación. Omitilo para iniciar un hilo nuevo.",
    )


class TaskAccepted(BaseModel):
    job_id: UUID
    thread_id: UUID
    status: Literal["PENDING"]
    status_url: str


class TaskStatus(TaskRequest):
    job_id: UUID
    thread_id: UUID
    status: Literal["PENDING", "RUNNING", "DONE", "FAILED"]
    result: str | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with conectar() as redis:
        await redis.ping()
        app.state.redis = redis
        yield


app = FastAPI(title="AIComerx · Análisis de ventas", lifespan=lifespan)


@app.post("/tasks", status_code=202, response_model=TaskAccepted)
async def crear_tarea(payload: TaskRequest, request: Request):
    job_id = str(uuid4())
    thread_id = str(payload.thread_id or uuid4())
    job = {
        "job_id": job_id,
        "thread_id": thread_id,
        "pedido": payload.pedido,
        "status": "PENDING",
        "result": None,
        "error": None,
        "created_at": ahora(),
        "started_at": None,
        "finished_at": None,
    }
    try:
        await encolar(request.app.state.redis, job)
    except RedisError as error:
        raise HTTPException(503, "No se pudo confirmar el encolado en Redis") from error
    return {
        "job_id": job_id,
        "thread_id": thread_id,
        "status": "PENDING",
        "status_url": f"/tasks/{job_id}",
    }


@app.get("/tasks/{job_id}", response_model=TaskStatus)
async def consultar_tarea(job_id: UUID, request: Request):
    try:
        job = await leer(request.app.state.redis, str(job_id))
    except RedisError as error:
        raise HTTPException(503, "Redis no está disponible") from error
    if job is None:
        raise HTTPException(404, "Trabajo no encontrado")
    # Los trabajos anteriores usaban su job_id como identificador del hilo.
    return {**job, "thread_id": job.get("thread_id") or str(job_id)}
