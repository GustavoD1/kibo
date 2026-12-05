# Kibo, la app de escritorio — diseño

Fecha: 2026-12-04 · Estado: borrador para aprobar · Versión de partida: Kibo Core v0.2.0

## 1. Intención

El dueño quiere tener Kibo **más a mano y visual**: una app de escritorio completa, con backend y frontend, al estilo
de las apps de Claude o ChatGPT, que haga todo lo que hoy hace Kibo Core en la terminal, pero con clics.

Regla de fondo: **la app no tiene lógica propia; se alimenta de Kibo Core.** Cada mejora del motor llega a la app
sin tocarla, y la app y el motor siempre van en la misma versión.

## 2. Objetivos, no objetivos y anti-objetivos

**Objetivos**
- Dos modos, como Chat y Code en la app de Claude:
  - **Chat:** hablar con Kibo (vault, web, Apple Intelligence, IAs externas) y pasarle archivos: fotos y documentos.
  - **Core:** lo que hoy es `kibo core <carpeta>`: una carpeta abierta, cambios propuestos con diff y tu «sí».
- Las acciones generales tienen botón propio y las preguntas «s/n» se responden con botones. Los comandos `/` siguen
  existiendo en el cuadro de texto, con un menú que los reúne todos (sección 6).
- Chats guardados en local, con lista, borrado y aviso.
- Fotos entendidas **en local**, con el mismo modelo Qwen3.5 que ya usa Kibo.
- Dos formas de instalar: por comandos, como hoy, más `kibo app`; o con un `.dmg` que lo instala todo solo.
- Aspecto profesional: la interfaz final se diseña con las skills `frontend-design` y `/ui-ux`, una vez hecho el
  backend.

**No objetivos (v1)**
- Windows y Linux: el cascarón de Tauri los soporta, pero el motor solo corre hoy en macOS con Apple Silicon. La app
  sale primero para Mac. Se sigue sin cerrar la puerta: nada de Swift ni de APIs que solo existan en Mac en la app.
- Sincronizar chats entre dispositivos o con la nube.
- Varios usuarios.

**Anti-objetivos (sería un fracaso aunque funcionara)**
- Que la app duplique lógica del motor, de modo que una mejora en Kibo Core no llegue a la app.
- Que la app y el motor puedan quedar en versiones distintas.
- Que la terminal cambie de aspecto o pierda funciones: Kibo Core en la terminal sigue idéntico.
- Que algo salga del Mac sin el «sí» del dueño, como hoy: fotos y chats incluidos.

## 3. Restricciones

- Repo `GustavoD1/kibo`, flujo del `CONTRIBUTING.md`: una rama y un PR por funcionalidad, CI en verde (`tests` y
  `lint`), merge commit, rama borrada. Versiones `vX.Y.Z`; el workflow de release publica cada tag.
- El motor es Python 3.13 y sincrónico. Habla con el usuario solo a través de `kibo/ui.py`: `answer`, `info`, `warn`,
  `error`, `ok`, `step`, `thinking` y `ask`. `ask` aparece en 13 sitios, siempre con opciones de una letra
  («s = sí · n = no · t = sí a todos»).
- Solo hay un modelo cargado a la vez (`kibo/server.py`, `mlx_lm.server` en el puerto 8080).
- Ya están instalados, como dependencias de `mlx-embeddings`: `mlx-vlm` 0.8.2 (entiende Qwen3.5), `fastapi`, `uvicorn` y
  `websockets`. El backend no necesita dependencias nuevas; se declaran explícitas en `pyproject.toml`.
- Una instalación con `uv tool install git+…` no ejecuta Node, así que la interfaz compilada tiene que ir en el repo o en
  el paquete.
- Medido el 2026-12-04, en el Mac del dueño, con `mlx-community/Qwen3.5-9B-4bit`, que ya incluye la parte de visión
  (333 tensores): carga 5,95 GB y, con una imagen de 1024×768, el pico es de **7,1 GB**, con 120 tokens en 5,8 s.
  Cabe en 16 GB.

## 4. Enfoques considerados

| | Enfoque | A favor | En contra |
|---|---|---|---|
| A | App dentro del paquete `kibo`: backend Python + interfaz web servida por el motor, ventana con pywebview | un repo, una versión, se actualiza con el motor | sin `.dmg` ni icono propio; menos «app» |
| B | App Tauri separada que lanza el motor | `.dmg`, Dock, actualizador propio | dos cosas que versionar; si se desincronizan, se rompe; Rust en el proyecto |
| C | App nativa SwiftUI | la más nativa en Mac | solo Mac, choca con Windows/Linux |
| **A+B** | **Cascarón Tauri (Rust) que arranca el motor y muestra la interfaz que sirve el propio motor** | **lo profesional de B (.dmg, Dock, atajo global) y la actualización automática de A** | **Rust solo hace la parte nativa** |

**Elegido: A+B** (decisión del dueño). Electron se descartó: hace lo mismo que B pero pesa unas diez veces más.
Escribir el backend en Rust también se descartó: obligaría a reescribir el motor y la app dejaría de actualizarse con
él.

## 5. Arquitectura

```
┌──────────── Kibo.app (Tauri, Rust) ─────────────┐
│ ventana · Dock · menú · atajo global · notifs.  │
│ instalador del primer arranque · ciclo de vida  │
│  └─ webview → http://127.0.0.1:<puerto>/?t=<token>
└──────────────────────┬──────────────────────────┘
                       │ arranca/para: `kibo serve --port 0`
┌──────────────────────▼──────────── paquete `kibo` (Python) ─┐
│ kibo/app/server.py   FastAPI: REST + WebSocket de eventos   │
│ kibo/app/sink.py     «ui» que emite eventos en vez de pintar│
│ kibo/app/chats.py    chats guardados                        │
│ kibo/app/web/        interfaz compilada (React + TypeScript)│
│ motor de siempre: __main__ (handle_one…), core, edits, …    │
└─────────────────────────────────────────────────────────────┘
```

- **Cascarón (Rust, carpeta `app/` del repo).**
  - Arranca `kibo serve`, lee de su salida estándar el puerto y el token, y carga esa URL.
  - Al cerrar, para el servidor y descarga el modelo, como `kibo --parar`.
  - No contiene interfaz ni lógica de Kibo.
- **Backend (`kibo serve`).**
  - Escucha solo en `127.0.0.1`, en un puerto libre, y exige un token aleatorio en cada petición y en el WebSocket.
  - Sirve la interfaz y la API.
  - Ejecuta los turnos del motor en un hilo de trabajo, **uno a la vez**: el motor es sincrónico y solo hay un modelo
    cargado.
- **El seam de `ui.py`.**
  - `ui.py` pasa a delegar en un *sink* intercambiable. El de la terminal es el de siempre (mismo aspecto, mismo
    código); el de la app convierte cada llamada en un evento.
  - `ask` en la app emite un evento `question` con opciones estructuradas y bloquea el hilo hasta que llega la respuesta
    del clic.
  - Para no tener que adivinar las opciones a partir del texto, `ui.ask` acepta un parámetro opcional `options`, y los 13
    sitios que lo llaman se actualizan. La terminal sigue mostrando lo mismo.
- **Parar un turno** *(decisión mía)*: hay un botón Parar, como en Claude o ChatGPT, que equivale al Ctrl+C de la
  terminal.
  - El backend marca el turno como cancelado.
  - Cierra la petición HTTP al servidor del modelo, lo que corta la generación.
  - Mata los procesos hijos del turno (CLIs de IAs externas, WhisperKit).
  - El motor comprueba la marca entre pasos lentos (carga del modelo, búsqueda web, cada paso de un plan) y sale como
    hoy sale con `KeyboardInterrupt`. Una pregunta pendiente se cancela si el dueño para, cambia de chat o cierra la
    app.
- **Eventos que recibe la interfaz** (lista de partida): `thinking`, `info`, `warn`, `error`, `ok`, `step`, `answer`
  (texto, modelo, segundos, fuentes, URLs, avisos, traza), `question` (id, texto, opciones), `changes` (diffs
  propuestos), `status` (RAM, modelo cargado), `voice` (grabando o transcribiendo) y `done`.
- **Interfaz:** React + TypeScript + Vite, en `kibo/app/web/`. La versión compilada (`dist/`) se versiona en el repo
  para que `uv tool install git+…` funcione sin Node. La CI comprueba que `dist/` coincide con el código fuente.

## 6. Pantallas y funciones

Maquetas de estructura validadas con el dueño (sesión de diseño del 2026-12-04). El aspecto final lo deciden después
`frontend-design` y `/ui-ux`.

**Barra lateral, de arriba abajo**
1. Logo **B**: el ninja en vector sobre fondo oscuro (capucha, rendija de los ojos y cinta roja con los lazos), más el
   nombre.
2. Selector **Chat | Core**. Cada modo tiene su propia lista de chats.
3. «＋ Nuevo chat», o en Core «＋ Nueva sesión en carpeta…».
4. **Skills**, **Planes** y **Propuestas**, esta última con un contador de las pendientes, al mismo nivel que «Nuevo
   chat».
5. Separador y, debajo, los chats agrupados por fecha (en Core, por carpeta).
6. Abajo del todo: Ajustes y el espacio que ocupan los chats.

**Modo Chat**
- Barra superior: selector de modelo (Auto, Apple, los locales y las IAs externas), el modelo cargado con la RAM libre,
  y «Leer en voz alta».
- Mensajes con adjuntos. Cada respuesta lleva el modelo, el tiempo, las fuentes, 👍/👎 y Copiar.
- Cuadro de texto con: adjuntar (también arrastrar), micro y enviar (Parar mientras responde). El modelo se elige
  arriba. Sin botón de internet ni botón `/` (decisión del dueño, 2026-12-05; ver «Aspecto y Ajustes»).

**Modo Core**
- La carpeta abierta (selector nativo de carpetas) y «Deshacer último cambio».
- Árbol de archivos a la derecha, marcando los que cambian.
- Cada cambio propuesto es una tarjeta con su diff y los botones Aplicar, Rechazar y Aplicar todos.
- El botón Plan.

**Skills**
- Tres grupos: las que Kibo propone en el cierre del día (Instalar, Ver, Descartar), las del dueño, y las propias de
  Kibo, que no se pueden borrar.
- «＋ Añadir skill» abre una ventana con dos pestañas:
  - **Manual:** formulario con los campos de `SkillDraft`: nombre, título, qué hace, cuándo se activa, palabras clave,
    herramientas (de `planner.TOOL_DESC`), peso, qué necesita, pasos, resultado y «Nunca». Un botón: Guardar. Se valida
    con `skills.validate` y se instala con `skills.install`.
  - **Con Kibo:** un chat que usa el flujo actual (`create_skill_flow`). Kibo rellena los mismos campos y el dueño los
    aprueba antes de instalar.

**Planes:** lista de los planes guardados en `propuestas/*-plan-*.md`, con el estado de cada paso y botones para seguir,
cambiar o descartar (lo que hoy es `/plan`).

**Propuestas:** lista de las notas de `propuestas/` con `status: pending`, con Aprobar y Rechazar. Aprobar sigue el
protocolo del vault: pone `status: approved`, la fecha y el texto en `## Decision`.

**Comandos: botones solo para lo general y el menú `/` para todo lo demás** (decisión del dueño)

Un botón por comando no escala, sobre todo cuando haya muchas skills. Funciona como en Claude:
- **Al escribir `/`** en el cuadro de texto se abre un menú que se filtra mientras escribes. Reúne los comandos de Kibo
  (`/plan`, `/contexto`, `/arbol`, `/estado`, `/fuentes`, `/consolidar`…) y **las skills instaladas**, que se lanzan
  por su nombre (`/correo-formal …`).
- **Botón propio** solo para lo general y frecuente: Nuevo chat, adjuntar, micro, selector de modelo, Enviar
  y Parar, «Leer en voz alta», 👍/👎 en cada respuesta, «Deshacer último cambio» en Core, y los botones de cada
  pregunta («s / n / t»; las de texto libre, como «¿Qué cambio?», son un campo de texto).
- Las secciones Skills, Planes y Propuestas de la barra lateral siguen ahí para verlas y gestionarlas.
- Lanzar una skill con `/nombre` es nuevo también en el motor *(decisión mía)*: fuerza esa skill en vez de adivinarla
  por las palabras clave, y la terminal lo gana igual.
- Las herramientas de desarrollo siguen solo en la terminal en v1: `--dataset`, `--entrenar`, `--comparar`,
  `kibo setup --nightly/--sin-cierre` y `kibo tool lint/eval/status`.

### Aspecto y Ajustes (decisiones del dueño, 2026-12-05)

Elegido con maquetas (`aspecto-chat.html` y `aspecto-v2.html` en `.superpowers/brainstorm/`).
- **Un solo estilo, el A («Capucha»)**, con dos juegos de colores:
  - **Oscuro:** fondo `#232836`, barra lateral `#1c202b`, superficies `#2b3140`, burbuja del dueño `#3b4252`, texto
    `#e7e9ef`, jade `#4fd1a5`, rojo `#e5484d`.
  - **Claro (colores «Libreta»):** fondo `#f4f6f2`, barra lateral `#e7ebe4`, superficies blancas, texto `#1f2430`,
    jade de texto `#17795a`, rojo `#c8373c`.
  - Las respuestas van en la letra del sistema, sin burbuja, y los mensajes del dueño en burbuja a la derecha.
  - El chat abierto lleva una cinta roja a la izquierda. Mientras Kibo piensa, una cinta roja ondea; con
    «reducir movimiento» se queda quieta.
- **Iconos de línea fina** (trazo de 1,6, puntas redondas), nunca emojis: adjuntar, micro, enviar, Skills, Planes,
  Propuestas, Ajustes, leer en voz alta, 👍/👎 y Copiar.
- **Ajustes:**
  - **Apariencia:** Automático, que sigue el modo claro u oscuro de macOS, Claro u Oscuro. Lo guarda la interfaz.
  - **Buscar en internet cuando haga falta:** un interruptor. Escribe `[web] enabled` en `kibo.toml` y vale desde el
    siguiente mensaje. Kibo sigue decidiendo solo cuándo una pregunta lo necesita.
  - **Versión de Kibo:** la versión instalada y un botón «Buscar actualizaciones», que consulta la última release del
    repositorio en GitHub. Si hay una más nueva, la ofrece; tras el «sí» del dueño la instala con
    `uv tool install --python 3.13 --force git+https://github.com/GustavoD1/kibo@vX.Y.Z` y pide reiniciar Kibo. En modo
    desarrollo (instalación editable) dice que es una copia de desarrollo y no ofrece nada. El cascarón de Tauri se
    actualiza en la fase 4–5.
  - Además: Leer en voz alta, Mostrar cómo decido (detalles) y el espacio de los chats, con «Borrar todos».

## 7. Chats guardados

- Cada chat es un JSON en `<vault>/.kibo/chats/<modo>/<id>.json`, con título, fechas, modo, carpeta, mensajes, adjuntos
  y la memoria del motor (`Session.turns`). Los adjuntos se copian a `.kibo/chats/files/<id>/`. Nada se sube a ningún
  sitio.
- Al guardar el primer chat sale un aviso, una sola vez: «Tus chats se guardan solo en este Mac, dentro de tu vault. Si
  ya no usas uno, bórralo para ahorrar espacio.» Ajustes muestra el espacio total y permite borrar chats sueltos o
  todos.
- Al abrir un chat guardado, el motor **siempre** recupera su `Session` del JSON, igual que si nunca se hubiera
  cerrado.
- **Skill de Kibo «guardar chat en memoria»** (como `/mem guarda`, pero para Kibo) *(decisión mía sobre cuándo y
  dónde)*:
  - Solo se ejecuta cuando el dueño la pide, con el botón «Guardar en memoria» del chat o diciéndolo. Nunca es
    automática: cada ejecución carga un modelo y escribe en el vault.
  - Primero copia la conversación a `raw/chats/YYYY-MM-DD-<slug>.md`. Es una carpeta nueva que escribe Kibo una sola vez,
    como `raw/research/`.
  - Después escribe un borrador en `wiki/` con lo decidido y lo pendiente, que cita ese archivo en `sources`. Así se
    cumple la regla de fuentes del vault, y borrar el chat de la app no deja la página huérfana.
  - En chats nuevos, Kibo encuentra esa página como encuentra cualquier nota, así que «retoma lo del contrato»
    funciona sin abrir el chat viejo.
  - Añadir `raw/chats/` cambia la tabla del vault en el `AGENTS.md` de la plantilla. En el vault del dueño se aplica con
    una propuesta, como pide su `AGENTS.md`.

## 8. Fotos con un modelo local

- Las imágenes se entienden con **el mismo Qwen3.5** que ya usa Kibo, cuyas descargas ya traen la parte de visión,
  cargado con `mlx-vlm`. No hay modelo nuevo que descargar.
- Un turno con imagen cambia el servidor del modelo a `mlx_vlm.server`, con el mismo modelo y el mismo puerto, igual que
  hoy se cambia de perfil. Los turnos de texto siguen con `mlx_lm.server`, como ahora. Nunca hay dos modelos cargados.
- El modelo para imágenes se elige por la RAM libre, como hoy (9B si cabe; si no, 4B). Gemma 4, el modelo `foco` de
  24 GB, no se usa para imágenes en v1.
- Las imágenes se reducen antes a un tamaño máximo (por defecto, 1024 px en el lado mayor) para limitar memoria y
  tiempo.
- Los documentos adjuntos (PDF, Word, Excel, PowerPoint, texto) se convierten a texto con los lectores que ya usa el
  motor y entran como contexto.
- **Qué puede hacer un turno con foto en v1** *(decisión mía)*:
  - Responde sobre la imagen con el historial del chat y, como texto, las notas del vault y la web si hacen falta.
  - No usa herramientas ni propone cambios de archivos. Para eso, el dueño describe lo que quiere en el siguiente
    mensaje, que ya va por la vía de texto.
  - Mientras el chat siga preguntando por la misma foto, se mantiene cargado el servidor de visión para no recargar
    unos 6 GB en cada turno.
  - Si el modelo elegido no tiene visión (como el modelo de código Qwen3-Coder en Core), se usa el Qwen3.5 que quepa.
- Mandar fotos a una IA externa **no** está en v1, porque las delegaciones de hoy solo envían texto. Encaja con la idea
  de delegar lo mínimo.

## 9. Instalación y actualizaciones

**Por comandos**
```bash
uv tool install --python 3.13 git+https://github.com/GustavoD1/kibo@vX.Y.Z
kibo init && kibo setup --descargar     # como hoy
kibo app                                 # abre la app
```
Si `Kibo.app` no está instalada, `kibo app` descarga el `.dmg` de la **misma versión** desde la release y lo instala en
`~/Applications` tras pedir permiso.

**Con el `.dmg`.** Se arrastra a Aplicaciones. **Sin firmar en v1** (decisión del dueño): sin cuenta de Apple Developer
por ahora, así que la release y el README explican cómo abrirlo la primera vez (clic derecho → Abrir, o quitar la
cuarentena). Por eso `kibo app`, que descarga la app sin cuarentena, es el camino recomendado. macOS volverá a pedir el
permiso del micrófono tras cada actualización; se acepta. La firma y la notarización se harán con la cuenta de pago si
el proyecto sigue adelante. En el primer arranque, unas pantallas de bienvenida con barra de progreso:
1. instalar `uv` si falta, con el instalador oficial;
2. `uv tool install kibo@<versión de la app>`;
3. crear el vault (`kibo init`, eligiendo dónde);
4. descargar los modelos según la RAM;
5. una prueba rápida.

**Versiones a la par.** La app sabe su versión. Si el `kibo` instalado tiene otra, ofrece igualarlo. Una release
nueva actualiza las dos partes juntas: `uv tool install …@vNUEVA` más el actualizador de Tauri para el cascarón.

**Modo desarrollo** *(decisión mía)*:
- Si el `kibo` instalado es editable (el recibo de `uv tool` dice `editable`), la app no compara versiones ni ofrece
  igualarlas.
- Sirve la interfaz desde el servidor de Vite si está en marcha y, si no, desde `dist/`.
- La CI recompila la interfaz y falla si `dist/` no coincide con el código fuente.

**Release.** El workflow de release, además de lo que hace hoy, construye el `.app` y el `.dmg` en el runner de macOS
y los añade a la misma release `vX.Y.Z`. La versión del cascarón (`app/src-tauri/tauri.conf.json`) se comprueba igual
que la de `pyproject.toml`.

## 10. Seguridad y privacidad

- El backend solo escucha en `127.0.0.1` y pide token. Ninguna otra app ni otro equipo puede hablar con él.
- Siguen todas las reglas del motor: la carpeta abierta es el límite, `privado/` no existe, los cambios se escriben solo
  con «sí» y los `.env` y las claves se rechazan.
- **App y terminal a la vez** *(decisión mía)*: pueden convivir, porque comparten el servidor del modelo.
  - Un bloqueo entre procesos (un archivo en `.kibo/`) hace que solo un proceso use el modelo a la vez; el otro
    espera y avisa.
  - La app solo para al salir el servidor que arrancó ella, nunca uno de la terminal o del cierre nocturno.
  - De paso se arregla el problema conocido de que dos `kibo` se pisan el puerto 8080.
- El micrófono lo usa el motor, que es un proceso hijo de la app. La app declara `NSMicrophoneUsageDescription`, así
  que macOS pide permiso a nombre de Kibo.

## 11. Orden de construcción

Cada fase es una rama y un PR, según el flujo del repo:
1. **Backend:** el sink de `ui.py` (con la terminal intacta y probada), `kibo serve`, eventos, chats guardados y su API.
2. **Fotos:** el servidor `mlx-vlm` para turnos con imagen, adjuntos y medición en el nivel de 16 GB.
3. **Interfaz:** con `frontend-design` y `/ui-ux`, a partir de las maquetas. Incluye Skills, Planes y Propuestas.
4. **Cascarón Tauri y `kibo app`:** ventana, Dock, atajo, icono B y ciclo de vida.
5. **`.dmg` e instalador del primer arranque**, más su paso en el workflow de release.
6. **Skill «retomar chat»** en la plantilla del vault.

## 12. Lo que queda en manos de quien lo construya

- La forma exacta de la API REST y de los eventos, el formato JSON de los chats y la organización interna de
  `kibo/app/`.
- Cómo se dibuja el icono final a partir del boceto B, en todos los tamaños.
- La librería de componentes y los detalles visuales, que se deciden con las skills de diseño.
- Las pruebas: cada fase deja tests rápidos en la CI y, si toca el motor, `live_smoke` y `live_edits` en verde.

## 13. Abierto

- Nada. Para más adelante: firmar y notarizar el `.dmg` con una cuenta de Apple Developer.
