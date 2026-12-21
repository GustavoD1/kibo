# Kibo: sistema de diseño «Hanten»

El *hanten* es la chaqueta de faena de las cuadrillas de oficio japonesas: tela índigo, el emblema del gremio teñido en
blanco y un dibujo de eslabones en el bajo. Kibo es el ninja que hace de capataz; cada IA lleva su emblema.

Todo cambio de interfaz parte de aquí. Los valores viven en `kibo/app/web/src/theme.css`; `theme.contrast.test.ts` comprueba el
contraste de cada pareja.

## Color
| Nombre | Variable | Claro | Oscuro | Para qué |
|---|---|---|---|---|
| Agua | `--bg` | `#EDF3F6` | `#122631` | Fondo |
| Hoja | `--sheet` | `#FAFCFD` | `#1A3341` | Donde se escribe: cuadro de texto, diálogos, menús |
| Retal | `--patch` | `#DCE7ED` | `#203D4C` | Bloques sin borde: lo que pide el dueño, código, elección activa |
| Tinta | `--txt` | `#13212B` | `#E4EDF1` | Texto |
| Tinta suave | `--soft` / `--dim` | `#334855` / `#4B5E6B` | `#C3D2DA` / `#9DB3C0` | Texto secundario |
| Tela | `--cloth` | `#143F58` | `#17455F` | Lateral y botón principal en claro |
| Cinta | `--band` | `#C0301C` | `#F2654B` | Solo «aquí y ahora» |
| Enlace | `--link` | `#0A6078` | `#6CC4DA` | Enlaces y foco |
| Filete / borde | `--line` / `--edge` | `#C2D0D8` / `#6F8492` | `#2E4C5C` / `#718B9A` | Separar filas / borde de controles |

**La cinta roja significa una sola cosa: está pasando ahora** (Kibo trabaja, el micrófono graba, Parar). No es color de marca para
botones, ni de error, ni de borrar. Los errores se dicen con palabras y una barra de tinta; lo que se borra, con «−» y tachado.

En oscuro la tela tiene que seguir viéndose azul. Si parece negra, está mal.

## Letra
- **Rótulo** (`--sign`): Hiragino Sans, peso 800. Marca, títulos de página y nombres propios (proyectos, IAs). Es letra de cartel
  japonesa, viene en todos los Mac y trae tildes, ñ, ¿ y €. En otros sistemas cae a Yu Gothic, Noto Sans JP o la del sistema.
- **Trabajo**: la del sistema. Todo lo demás.
- Tamaños: 12,5 · 14 · 15 · 18 · 30. El texto de lectura va a 15/1,6 y no pasa de 72 caracteres por línea.
- Mayúscula solo al empezar. Nada de versalitas ni etiquetas encima de los títulos.

## Forma
- Tela recta: sin esquinas redondeadas, sombras, degradados ni desenfoques.
- Lo único redondo son los emblemas.
- Primero espacio y retales; el filete solo separa filas de una misma lista.
- Todo a la izquierda, sobre dos columnas: el margen (emblema, quién) y el trabajo.

## Marca y emblemas
- La marca es «kib» y la cabeza del ninja como «o». Nunca dentro de un cuadrado.
- El icono de la app es la cara a sangre: la tela llena el icono y la cinta lo cruza de lado a lado.
- Los emblemas (`Mark.tsx`) son discos macizos con la figura calada, a partir de *kamon* tradicionales. No se copian logotipos de
  nadie. Un modelo desconocido lleva el ojo de serpiente (anillo y punto).

| Emblema | Quién |
|---|---|
| Cabeza del ninja | Kibo |
| Pino | Bonsai |
| Cuatro rombos | Gemma |
| Tres barras | Qwen |
| Coma | Apple Intelligence |
| Abanico | Claude |
| Pareja de lunas | Gemini |
| Escuadra | OpenCode |
| Carta doblada | IAs que se copian a mano |
| Brocal de pozo | Codex |

- El dibujo de eslabones (*yoshiwara-tsunagi*) va solo en el bajo del lateral.

## Texto
- Los botones dicen lo que hacen: «Retomar», «Abrir carpeta», «Enviar». Con palabra, no con icono.
- El estado se escribe: «Listo», «Cargado», «Faltan 1,3 GB». Nunca un punto de color.
- Un error dice qué ha pasado y qué hacer.

## Movimiento
Uno solo: la cinta se ata (se despliega una vez) cuando Kibo empieza a trabajar. Lo demás responde a un clic. Con
«reducir movimiento», nada se mueve.

## Prohibido
Pastillas y puntos de color · microtextos decorativos · la última palabra del título en otro color · degradados, resplandores y
desenfoques · filas de tres o cuatro tarjetas iguales · todo centrado · el mismo redondeo en todo · oscuro con un solo acento ·
crema con naranja · iconos de línea genéricos · tarjetas que se levantan al pasar el ratón · logo de cuadrado con símbolo dentro.
