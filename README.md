# AIComerx v2

AIComerx compara ventas mensuales por producto, calcula variaciones en pesos y porcentajes y entrega un informe con ranking, conclusiones y fuentes. Los importes salen de SQLite. La búsqueda semántica recupera un criterio comercial ficticio y el informe cita la sección aplicada al evaluar la prioridad de revisión.

Proyecto final de AI Engineering · Coderhouse. El repositorio usa datos ficticios.

## Arquitectura

```mermaid
flowchart TD
    Entrada["Worker invoca el grafo"] --> Supervisor["Supervisor"]
    Supervisor -->|Necesita datos| Investigador["Investigador"]
    Investigador --> Ventas["Ventas SQLite"]
    Investigador --> RAG["Buscar criterio comercial"]
    Ventas --> Hallazgos["Ventas y evidencia documental"]
    RAG --> Hallazgos
    Hallazgos --> Supervisor
    Supervisor -->|Investigación disponible| Analista["Analista"]
    Analista -->|Variaciones y ranking| Supervisor
    Supervisor -->|Análisis disponible| Sintesis["Síntesis"]
    Sintesis -->|Borrador con fuentes| Supervisor
    Supervisor -->|Informe validado| Informe["Informe final"]
    Supervisor -->|Límite o pedido inviable| Fallo["Cierre sin informe"]
```

FastAPI valida el pedido y lo encola en Redis. Un worker consume la cola y ejecuta el grafo. Arize Phoenix reúne las trazas de ejecución. Cada tarea tiene un `job_id`. Un mismo `thread_id` permite recuperar en Redis el contexto de una conversación entre pedidos y tras reiniciar el worker.

### Decisiones técnicas

| Decisión | Motivo |
|---|---|
| SQLite para ventas de ejemplo | Permite reproducir los importes y citar cada fila por producto y período. |
| RAG vectorial sobre el procedimiento | El Investigador busca por similitud de coseno en cuatro secciones y usa `PC-01.3` cuando la recupera primero. El índice local es regenerable y conserva texto, vector e identificador. |
| Cálculos deterministas | Python calcula diferencias, porcentajes y ranking. Una base en cero conserva la diferencia en pesos y deja el porcentaje sin calcular. |
| Supervisor con avance y revisión | Los artefactos válidos habilitan el siguiente nodo. El modelo interpreta el pedido y revisa el borrador. Un límite de pasos acota los reintentos. |
| Contratos Pydantic | La API valida entradas y salidas. El grafo valida períodos, filas, análisis, evidencia y decisiones de enrutamiento. |
| Operaciones no bloqueantes | OpenAI y Redis se consumen con clientes asíncronos. La herramienta de SQLite usa el driver síncrono en el executor de LangChain. |
| Respuestas ante datos faltantes | Sin ventas para los períodos solicitados, la tarea termina en `FAILED`. Si solo falta el criterio documental, presenta las cifras y explicita que la prioridad no se pudo determinar. |

## Arranque local

### Requisitos previos

- Python 3.12 o posterior, Git y una clave de OpenAI.
- Redis accesible en `127.0.0.1:6379`, con comandos JSON y Search para el checkpointer. En Windows, la configuración probada usa Redis en Ubuntu/WSL. Con la instalación Snap de la demo, verificá en WSL con `snap run redis.cli ping` y `snap run redis.cli COMMAND INFO JSON.SET FT.CREATE`. Esperá `PONG` y la definición de ambos comandos. Si usás otra instalación de Redis, empleá su cliente equivalente.
- El puerto `8002` debe estar libre. Phoenix usa el puerto local `6006`.

Desde la raíz del clon, copiá la configuración de ejemplo una sola vez y completá `OPENAI_API_KEY` en `.env`.

```powershell
Copy-Item .env.example .env
```

Para levantar API, worker y Phoenix con un comando en Windows:

```powershell
py -3.12 run_local.py
```

En un entorno con Python 3.12 o posterior invocable como `python3`, el equivalente es `python3 run_local.py`. El primer arranque instala dependencias en entornos virtuales separados para la aplicación y Phoenix, prepara los datos de ejemplo y genera el índice si falta. Si Phoenix ya está activo en `6006`, el script usa esa instancia. Los procesos iniciados por el script se detienen con `Ctrl+C`. Redis es un servicio previo.

- [Swagger](http://127.0.0.1:8002/docs)
- [Phoenix](http://127.0.0.1:6006), proyecto `aicomerx-ventas`

## Demo

Cuando la terminal muestre `Worker de ventas listo`, enviá este cuerpo a `POST /tasks`:

```json
{
  "pedido": "Compará las ventas de septiembre y octubre de 2026. Calculá la variación por producto en pesos y en porcentaje. Prepará un informe con conclusiones y fuentes. Incluí un ranking de mayor a menor variación porcentual y destacá qué producto tuvo el mayor crecimiento. Indicá si algún producto requiere revisión prioritaria según el procedimiento comercial y citá la sección aplicada."
}
```

La API devuelve `202` con `job_id`, `thread_id` y `status_url`. Consultá `GET /tasks/{job_id}` hasta obtener `DONE`. El informe esperado destaca a Cruceta GMB con **+20 %** y cita `PC-01.3` para explicar que la caída de **−10 %** de Óptica Kangoo queda por debajo del umbral de revisión. La Tanza aparece en la tabla con una base de **$0**, sin porcentaje calculable.

Para continuar un hilo, enviá un nuevo pedido con el mismo `thread_id` y el texto «Usá los mismos períodos del informe anterior e incluí el ranking». La tarea nueva recibe su propio `job_id`.

## Pruebas y evidencias

| Caso | Resultado observado | Traza |
|---|---|---|
| 01 · Flujo completo | `DONE`. Ranking y criterio `PC-01.3`. El descenso de 10 % no activa revisión. | [Phoenix](evidencias/01_base_phoenix.png) |
| 02 · Umbral | `DONE`. Una caída de exactamente 15 % activa revisión. | [Phoenix](evidencias/02_umbral_phoenix.png) |
| 03 · Memoria | `DONE`. Los períodos se recuperan con el mismo hilo después de reiniciar el worker. | [Phoenix](evidencias/03_memoria_phoenix.png) |
| 04 · Sin ventas | `FAILED`. El Investigador informa que faltan registros para los períodos solicitados. | [Phoenix](evidencias/04_sin_datos_phoenix.png) |
| 05 · Sin procedimiento | `DONE`. Conserva cifras y ranking y deja la prioridad sin determinar. | [Phoenix](evidencias/05_sin_procedimiento_phoenix.png) |

La carpeta [evidencias](evidencias/) contiene las respuestas de la API y las capturas correspondientes. Para guardar el JSON de una tarea ya ejecutada, usá `python registrar_evidencia.py <caso> <job_id>` con la API local activa.

## Alcance

La demo usa un worker, datos de ejemplo, un índice documental local y una API en loopback. La memoria del hilo guarda el contexto entre pedidos completados. Si el proceso se interrumpe después de consumir una tarea y antes de guardar el resultado, la cola de esta demo puede dejarla en `RUNNING`. La prioridad de revisión es una indicación en el informe.
