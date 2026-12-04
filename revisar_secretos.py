"""Revisa archivos de Git en el índice, el directorio de trabajo y los refs locales."""

import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath


PATRON = re.compile(
    rb"(?:sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,}"
    rb"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    rb"|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----)"
)


def git(*args: str, entrada: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *args], input=entrada, capture_output=True, check=True
    ).stdout


def es_env_privado(nombre: str) -> bool:
    base = PurePosixPath(nombre).name
    return base != ".env.example" and (base == ".env" or base.startswith(".env."))


def main() -> int:
    raiz = Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n")))
    os.chdir(raiz)
    hallazgos = set()
    objetos = {}

    for entrada in git("rev-list", "--objects", "--all").splitlines():
        oid, _, ruta = entrada.partition(b" ")
        if ruta:
            objetos[oid] = ("historial", os.fsdecode(ruta))

    archivos = set()
    for entrada in git("ls-files", "--stage", "-z").split(b"\0"):
        if entrada:
            datos, ruta = entrada.split(b"\t", 1)
            _, oid, _ = datos.split()
            nombre = os.fsdecode(ruta)
            archivos.add(nombre)
            objetos[oid] = ("índice", nombre)
            if es_env_privado(nombre):
                hallazgos.add(("índice", nombre, "archivo de entorno"))

    # Listar rutas históricas también detecta un .env cuyo contenido se deduplicó.
    for commit in git("rev-list", "--all").splitlines():
        for ruta in git("ls-tree", "-rz", "--name-only", commit.decode()).split(b"\0"):
            nombre = os.fsdecode(ruta)
            if es_env_privado(nombre):
                hallazgos.add(("historial", nombre, "archivo de entorno"))

    tipos = git("cat-file", "--batch-check", entrada=b"\n".join(objetos) + b"\n") if objetos else b""
    for entrada in tipos.splitlines():
        oid, tipo, *_ = entrada.split()
        if tipo == b"blob":
            origen, ruta = objetos[oid]
            if PATRON.search(git("cat-file", "blob", oid.decode())):
                hallazgos.add((origen, ruta, "patrón de credencial"))

    for nombre in archivos:
        ruta = raiz / nombre
        if ruta.is_file() and not ruta.is_symlink() and PATRON.search(ruta.read_bytes()):
            hallazgos.add(("carpeta de trabajo", nombre, "patrón de credencial"))

    for origen, ruta, motivo in sorted(hallazgos):
        print(f"{origen} | {ruta} | {motivo}")
    if hallazgos:
        print("Revisá los hallazgos antes de publicar. El informe no imprime valores.")
        return 1

    print("Sin hallazgos en archivos rastreados, índice e historial de los refs locales.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"No se pudo completar la revisión Git ({type(error).__name__}).") from None
