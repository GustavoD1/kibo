# Kibo: sistema de diseño «La cinta»

Kibo es un ninja con capucha gris y una cinta roja. De ahí salen los tres colores, que son también los de la terminal
(`kibo/ui.py`), y el único gesto propio de la interfaz. Todo lo demás es papel, texto y espacio.

Todo cambio de interfaz parte de aquí. Los valores viven en `kibo/app/web/src/theme.css`; `theme.contrast.test.ts` comprueba el
contraste de cada pareja.

## Color
| Nombre | Variable | Claro | Oscuro | Para qué |
|---|---|---|---|---|
| Papel | `--bg` | `#F4F6F2` | `#232836` | Fondo de todo, lateral incluido |
| Hoja | `--sheet` | `#FFFFFF` | `#2B3142` | La caja donde se escribe y los menús que flotan |
| Retal | `--patch` | `#EBEEE9` | `#2F3547` | Lo que dice el dueño, código, avisos y la fila elegida |
| Tinta | `--txt` | `#232836` | `#ECEFF4` | Texto |
| Capucha | `--soft` / `--dim` | `#3B4252` / `#5A6271` | `#C9CED9` / `#A3ABBA` | Texto secundario |
| Jade | `--link`, `--go` | `#17795A` | `#4FD1A5` | Lo que se puede tocar |
| Cinta | `--tie` / `--band` | `#E5484D` / `#C8373C` | `#E5484D` / `#FF8A8F` | Kibo trabaja ahora: trazo / texto |
| Filete / línea | `--line` / `--edge` | `#DBDFD9` / `#858C98` | `#3B4252` / `#7F889A` | Separar filas / borde de la caja donde se escribe |

- **Jade = se puede tocar.** Enlaces, acciones, foco, interruptores y la cinta de los iconos del lateral. Nunca como fondo de una zona.
- **Rojo = está pasando ahora.** Kibo trabaja, el micrófono graba, Parar. Aparte, solo la cinta de su cara. Ni errores ni borrar:
  los errores se dicen con palabras sobre un retal, y lo que se borra, con «−» y tachado.

## El gesto: la cinta
Kibo da la cara: la «o» del logo (`Face`, en `Mark.tsx`) va delante de cada respuesta suya. Quieta, lleva la cinta puesta; mientras
trabaja, se la ata una y otra vez. Sustituye a cualquier rueda o barra y es la única animación que no provoca el dueño. Con «reducir
movimiento» se queda puesta.

## El chat
- Lo del dueño, a la derecha y sobre un retal. Lo de Kibo, a la izquierda, sin caja, con su cara. Se sabe quién habla sin leer.
- La respuesta aparece según se escribe, y lo escrito se queda si se para a medias. Nunca hay una pantalla quieta sin decir qué pasa.
- El final de la conversación se queda a la vista, salvo que el dueño haya subido a leer.
- Se escribe en una caja: «+» para adjuntar, quién contesta, micrófono y enviar. Al dictar, el texto sale en la propia caja mientras se
  habla, y los dos botones pasan a ser descartar y terminar.

## Iconos
Son nuestros (`icons.tsx`), no de una biblioteca. Un trazo como el del logo, de 1,75 sobre 24, y un segundo trazo que lo ata: la cinta
(`.k`). En el lateral la cinta va en jade; en los botones, del color del botón. «IAs» es la cara de Kibo y «Skills», un shuriken.
- Con palabra al lado en el lateral. Solos, nada más que los que conoce todo el mundo: adjuntar, dictar, enviar, parar, copiar,
  escuchar, me gusta y no me gusta. Siempre con nombre para el lector de pantalla y al pasar el ratón (`IconButton`).
- No se pone un icono para decorar un título, una tarjeta o una fila.

## Letra
Una sola familia, la del sistema. La jerarquía la dan el tamaño, el peso y el espacio:

| Qué | Tamaño y peso |
|---|---|
| Título de página | 26, normal |
| La conversación y las notas | 15, normal |
| Nombre en una fila, elemento actual | 14, 600 |
| Interfaz | 14, normal |
| Títulos de sección y datos | 13, normal, `--dim` |

## Forma
- Una columna de 760 px centrada en su hueco, con el texto a la izquierda, igual en todas las páginas (`--gut`). Páginas: el nombre a la izquierda (190 px), lo que importa al lado, la acción al final.
- Las filas se separan con un filete de 1 px. No hay tarjetas.
- **Un botón es su palabra**, en jade, o uno de los iconos de arriba. Relleno solo la acción principal de la página o del diálogo, y como mucho una.
- Las acciones de una respuesta y quién la dio salen al pasar por ella, al enfocarla y siempre en la última.
- Esquinas con lógica: 20 px la caja donde se escribe; 18 px lo que dice el dueño, con la de abajo a la derecha en 5; redondos los
  botones de icono; 6 u 8 px lo que se pulsa y los retales; 8 a 12 px lo que flota (menús, buscador, diálogos); el resto, rectas.
- La página actual se marca en el lateral con un retal y peso; el chat abierto, con peso.

## Marca
«kibo» de un solo trazo; la «o» es el ninja: cabeza, cinta y dos ojos (`Mark.tsx`). El icono de la app es la misma cara de cerca, a
sangre: capucha, cinta y ojos (`app/icon.svg`; se generan los tamaños con `npx tauri icon ../icon.svg` desde `app/src-tauri`). La página
de arranque (`app/ui/index.html`) y el favicon no pasan por la compilación: colores y logo van copiados a mano.

## Texto
- Español de España, de tú, frases cortas. Cada texto dice algo que hace falta para usar Kibo; si no, sobra.
- Los nombres dicen lo que son: «IAs», «Proyectos», «Buscar». Nada temático.
- Una acción se llama igual en todas partes: «Retomar» es «Retomar» en Hoy, en Proyectos y en la página del proyecto.

## Lo que no se hace
Pastillas y puntos de color, etiquetas en mayúsculas sobre los títulos, degradados, resplandores, sombras, desenfoques, tarjetas iguales
en fila, iconos decorativos, todo centrado, elementos que se levantan al pasar el ratón, una palabra del titular en otro color.

## Accesibilidad
Texto 4,5:1 y formas 3:1 como mínimo, foco siempre visible, todo con teclado, estados dichos con palabras además del color.
