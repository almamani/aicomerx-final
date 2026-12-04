"""Prepara y levanta AIComerx, el worker y Phoenix con un comando."""

import hashlib
import os
import socket
import subprocess
import sys
import time
import venv
from pathlib import Path


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"


def preparar_entorno(carpeta: str, requirements: str) -> Path:
    entorno = ROOT / carpeta
    python = entorno / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(entorno)

    archivo = ROOT / requirements
    huella = hashlib.sha256(archivo.read_bytes()).hexdigest()
    registro = entorno / ".aicomerx-requirements"
    if not registro.is_file() or registro.read_text(encoding="ascii") != huella:
        subprocess.run([python, "-m", "pip", "install", "-r", archivo], cwd=ROOT, check=True)
        registro.write_text(huella, encoding="ascii")
    return python


def puerto_activo(puerto: int) -> bool:
    try:
        with socket.create_connection((HOST, puerto), timeout=0.3):
            return True
    except OSError:
        return False


def esperar_puerto(nombre: str, puerto: int, proceso: subprocess.Popen) -> None:
    limite = time.monotonic() + 60
    while time.monotonic() < limite:
        if proceso.poll() is not None:
            raise RuntimeError(f"{nombre} se detuvo al iniciar. Revisá su salida.")
        if puerto_activo(puerto):
            return
        time.sleep(0.25)
    raise RuntimeError(f"{nombre} no abrió el puerto {puerto} en 60 segundos.")


def detener(procesos: dict[str, subprocess.Popen]) -> None:
    for proceso in reversed(list(procesos.values())):
        if proceso.poll() is None:
            proceso.terminate()
    for proceso in procesos.values():
        try:
            proceso.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proceso.kill()
            proceso.wait()


def main() -> None:
    if sys.version_info < (3, 12):
        raise RuntimeError("Usá Python 3.12 o posterior.")
    if not (ROOT / ".env").is_file():
        raise RuntimeError("Copiá .env.example a .env y completá OPENAI_API_KEY.")
    if puerto_activo(8002):
        raise RuntimeError("El puerto 8002 ya está ocupado. Detené la API anterior.")

    falta_indice = not (ROOT / ".rag" / "procedimiento.json").is_file()
    if falta_indice and not (ROOT / "procedimiento_comercial.md").is_file():
        raise RuntimeError("Falta procedimiento_comercial.md en la raíz del proyecto.")

    python = preparar_entorno(".venv", "requirements.txt")
    subprocess.run(
        [python, "-c", "from settings import llm; import os; "
         "assert os.getenv('OPENAI_EMBEDDING_MODEL', '').strip(), 'Falta OPENAI_EMBEDDING_MODEL'"],
        cwd=ROOT,
        check=True,
    )
    # El seed preserva las filas existentes. El índice se genera solo si falta.
    subprocess.run([python, "setup_db.py"], cwd=ROOT, check=True)
    if falta_indice:
        subprocess.run(
            [python, "rag_procedimiento.py", "indexar", "procedimiento_comercial.md"],
            cwd=ROOT,
            check=True,
        )

    procesos = {}
    try:
        if puerto_activo(6006):
            print("Puerto 6006 activo. Se usará la instancia local de Phoenix.", flush=True)
        else:
            phoenix_python = preparar_entorno(".venv-phoenix", "requirements-phoenix.txt")
            procesos["Phoenix"] = subprocess.Popen(
                [phoenix_python, "-m", "phoenix.server.main", "serve"],
                cwd=ROOT,
                env={**os.environ, "PHOENIX_HOST": HOST, "PHOENIX_PORT": "6006"},
            )
            esperar_puerto("Phoenix", 6006, procesos["Phoenix"])

        procesos["FastAPI"] = subprocess.Popen(
            [python, "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", "8002"],
            cwd=ROOT,
        )
        esperar_puerto("FastAPI", 8002, procesos["FastAPI"])
        procesos["Worker"] = subprocess.Popen([python, "-m", "app.worker"], cwd=ROOT)
        print("Swagger: http://127.0.0.1:8002/docs | Phoenix: http://127.0.0.1:6006", flush=True)
        print("Esperá el mensaje «Worker de ventas listo» antes de enviar pedidos.", flush=True)
        while True:
            for nombre, proceso in procesos.items():
                if proceso.poll() is not None:
                    raise RuntimeError(f"{nombre} se detuvo (código {proceso.returncode}).")
            time.sleep(0.5)
    finally:
        detener(procesos)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAIComerx detenido.")
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None
