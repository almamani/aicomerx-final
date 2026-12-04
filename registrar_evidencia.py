"""Guarda la respuesta final de una tarea de AIComerx y ubica su traza por horario."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from uuid import UUID

API = "http://127.0.0.1:8002"
CASOS = {
    "01_base": "DONE",
    "02_umbral": "DONE",
    "03_memoria": "DONE",
    "04_sin_datos": "FAILED",
    "05_sin_procedimiento": "DONE",
}


def registrar(caso: str, job_id: UUID) -> bool:
    with urlopen(f"{API}/tasks/{job_id}", timeout=5) as respuesta:
        tarea = json.load(respuesta)

    if not isinstance(tarea, dict) or tarea.get("job_id") != str(job_id):
        raise ValueError("La API devolvio un identificador de tarea inesperado.")
    estado = tarea.get("status")
    if estado not in ("DONE", "FAILED"):
        raise ValueError(f"Tarea {estado}: espera a que termine y vuelve a consultar.")

    inicio = datetime.fromisoformat(tarea["started_at"]).astimezone()
    fin = datetime.fromisoformat(tarea["finished_at"]).astimezone()
    carpeta = Path(__file__).resolve().parent / "evidencias"
    carpeta.mkdir(exist_ok=True)
    destino = carpeta / f"{caso}_{job_id}.json"
    destino.write_text(json.dumps(tarea, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    esperado = CASOS[caso]
    print(f"{caso}: {estado} (esperado: {esperado})")
    print(f"Horario local para Phoenix: {inicio.isoformat()} a {fin.isoformat()}")
    print(f"Job ID: {job_id}")
    print(f"Thread ID: {tarea.get('thread_id') or job_id}")
    print(f"Evidencia: {destino}")
    return estado == esperado


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("caso", choices=CASOS)
    parser.add_argument("job_id", type=UUID)
    args = parser.parse_args()
    try:
        coincide = registrar(args.caso, args.job_id)
    except HTTPError as error:
        parser.exit(1, f"No se pudo consultar la tarea: HTTP {error.code}.\n")
    except URLError as error:
        parser.exit(1, f"No se pudo conectar con FastAPI: {error.reason}.\n")
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.exit(1, f"No se pudo guardar la evidencia: {error}\n")
    if not coincide:
        parser.exit(1, "El estado difiere del esperado. Revisa el JSON guardado.\n")


if __name__ == "__main__":
    main()
