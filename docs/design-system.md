# Kibo: sistema de diseño «La cinta»

Kibo es un ninja con capucha gris y una cinta roja. De ahí salen los tres colores, que son también los de la terminal
(`kibo/ui.py`), y el único gesto propio de la interfaz. Todo lo demás es papel, texto y espacio.

Todo cambio de interfaz parte de aquí. Los valores viven en `kibo/app/web/src/theme.css`; `theme.contrast.test.ts` comprueba el
contraste de cada pareja.

## Color
| Nombre | Variable | Claro | Oscuro | Para qué |
|---|---|---|---|---|
| Papel | `--bg` | `#F4F6F2` | `#232836` | Fondo de todo, lateral incluido |
| Hoja | `--sheet` | `#FFFFFF` | `#2B3142` | Solo menús que flotan |
| Retal | `--patch` | `#EBEEE9` | `#2F3547` | Código, avisos y la fila elegida |
| Tinta | `--txt` | `#232836` | `#ECEFF4` | Texto |
| Capucha | `--soft` / `--dim` | `#3B4252` / `#5A6271` | `#C9CED9` / `#A3ABBA` | Texto secundario |
| Jade | `--link`, `--go` | `#17795A` | `#4FD1A5` | Lo que se puede tocar |
| Cinta | `--tie` / `--band` | `#E5484D` / `#C8373C` | `#E5484D` / `#FF8A8F` | Kibo trabaja ahora: trazo / texto |
| Filete / línea | `--line` / `--edge` | `#DBDFD9` / `#858C98` | `#3B4252` / `#7F889A` | Separar filas / línea donde se escribe |

- **Jade = se puede tocar.** Enlaces, acciones, foco e interruptores. Nunca como adorno ni como fondo de una zona.
- **Rojo = está pasando ahora.** Kibo trabaja, el micrófono graba, Parar. Aparte, solo la cinta del logo. Ni errores ni borrar:
  los errores se dicen con palabras sobre un retal, y lo que se borra, con «−» y tachado.

## El gesto: la línea
Se escribe sobre una línea, no dentro de una caja. En reposo es gris; con el foco, jade; mientras Kibo trabaja, es la cinta roja
que se ata de lado a lado. Sustituye a cualquier rueda, barra o aviso de «pensando». Es la única animación que no provoca el dueño.
Con «reducir movimiento» se queda roja y quieta.

## Letra
Una sola familia, la del sistema. La jerarquía la dan el tamaño, el peso y el espacio:

| Qué | Tamaño y peso |
|---|---|
| Título de página | 26, normal |
| Lo que pregunta el dueño | 15, 600: hace de título de su respuesta. Más de 280 caracteres, peso normal con un filete |
| Respuestas y notas | 15, normal, 70 caracteres por línea |
| Nombre en una fila, elemento actual | 14, 600 |
| Interfaz | 14, normal |
| Títulos de sección y datos | 13, normal, `--dim` |

## Forma
- Una columna de 720 px alineada a la izquierda. Páginas: el nombre a la izquierda (190 px), lo que importa al lado, la acción al final.
- Las filas se separan con un filete de 1 px. No hay tarjetas.
- **Un botón es su palabra**, en jade. Relleno solo la acción principal de la página o del diálogo, y como mucho una.
- Las acciones de una respuesta salen al pasar por ella, al enfocarla y siempre en la última.
- Esquinas con lógica: 6 px lo que se pulsa y los retales; 8 a 12 px lo que flota (menús, buscador, diálogos); el resto, rectas.
- El elemento actual se marca con tinta y peso, no con un fondo.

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
