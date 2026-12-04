"""Indexa y busca secciones del procedimiento comercial de AIComerx."""

import argparse
import asyncio
import json
import math
import os
import re
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAIError

ROOT = Path(__file__).resolve().parent
INDEX_PATH = ROOT / ".rag" / "procedimiento.json"
ENCABEZADO = re.compile(r"^##[ \t]+(PC-\d+\.\d+)[ \t]+·[ \t]+([^\n]+)$", re.MULTILINE)


def leer_secciones(archivo: Path) -> list[dict[str, str]]:
    documento = archivo.read_text(encoding="utf-8-sig")
    encabezados = list(ENCABEZADO.finditer(documento))
    secciones = []
    for actual, siguiente in zip(encabezados, encabezados[1:] + [None], strict=True):
        fin = siguiente.start() if siguiente else len(documento)
        texto = documento[actual.end():fin].strip()
        if not texto:
            raise ValueError(f"La sección {actual[1]} está vacía.")
        secciones.append({"id": actual[1], "titulo": actual[2].strip(), "texto": texto})

    if not secciones or len({s["id"] for s in secciones}) != len(secciones):
        raise ValueError("El procedimiento debe tener secciones PC con identificadores únicos.")
    return secciones


def vector_unitario(vector: list[float]) -> list[float]:
    norma = math.hypot(*vector)
    if not norma or not math.isfinite(norma):
        raise ValueError("El servicio devolvió un embedding inválido.")
    return [valor / norma for valor in vector]


async def obtener_vectores(cliente: AsyncOpenAI, modelo: str, textos: list[str]) -> list[list[float]]:
    respuesta = await cliente.embeddings.create(model=modelo, input=textos, encoding_format="float")
    registros = sorted(respuesta.data, key=lambda dato: dato.index)
    if [dato.index for dato in registros] != list(range(len(textos))):
        raise ValueError("La respuesta de embeddings no coincide con los textos enviados.")
    return [vector_unitario(dato.embedding) for dato in registros]


async def indexar(cliente: AsyncOpenAI, modelo: str, archivo: Path) -> None:
    secciones = leer_secciones(archivo)
    # Incluimos el título para que el vector represente también el tema de la sección.
    textos = [f"{s['titulo']}\n{s['texto']}" for s in secciones]
    vectores = await obtener_vectores(cliente, modelo, textos)
    fragmentos = [
        {**seccion, "embedding": vector}
        for seccion, vector in zip(secciones, vectores, strict=True)
    ]
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Reemplazamos el índice completo solo después de generar todos los vectores.
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=INDEX_PATH.parent, delete=False
    ) as temporal:
        ruta_temporal = Path(temporal.name)
    try:
        indice = {"modelo": modelo, "documento": archivo.name, "fragmentos": fragmentos}
        ruta_temporal.write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")
        ruta_temporal.replace(INDEX_PATH)
    finally:
        ruta_temporal.unlink(missing_ok=True)
    print(f"Secciones indexadas: {len(fragmentos)} · Modelo: {modelo}")


async def buscar(cliente: AsyncOpenAI, consulta: str) -> list[tuple[float, dict]]:
    if not consulta.strip():
        raise ValueError("La consulta debe contener texto.")
    if not INDEX_PATH.is_file():
        raise ValueError("Primero generá el índice con el comando indexar.")

    indice = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    # El índice conserva el modelo de los documentos y lo reutiliza en la consulta.
    [vector] = await obtener_vectores(cliente, indice["modelo"], [consulta.strip()])
    coincidencias = [
        (math.sumprod(vector, fragmento["embedding"]), fragmento)
        for fragmento in indice["fragmentos"]
    ]
    coincidencias.sort(key=lambda resultado: resultado[0], reverse=True)
    return coincidencias


async def ejecutar(args: argparse.Namespace) -> None:
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise ValueError("Configurá OPENAI_API_KEY en .env.")
    async with AsyncOpenAI(timeout=30) as cliente:
        if args.comando == "indexar":
            modelo = os.getenv("OPENAI_EMBEDDING_MODEL", "").strip()
            if not modelo:
                raise ValueError("Configurá OPENAI_EMBEDDING_MODEL en .env o en PowerShell.")
            await indexar(cliente, modelo, args.archivo)
        else:
            for posicion, (similitud, fragmento) in enumerate(await buscar(cliente, args.consulta), 1):
                print(f"{posicion}. {fragmento['id']} · {fragmento['titulo']} ({similitud:.4f})")
                if posicion == 1:
                    print(f"{fragmento['texto']}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    comando_indice = comandos.add_parser("indexar")
    comando_indice.add_argument("archivo", type=Path)
    comando_busqueda = comandos.add_parser("buscar")
    comando_busqueda.add_argument("consulta")
    try:
        asyncio.run(ejecutar(parser.parse_args()))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    except OpenAIError as error:
        parser.exit(1, f"Falló la solicitud de embeddings ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
