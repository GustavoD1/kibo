# Propuestas

Aquí Kibo pide permiso. Cada archivo es una propuesta con `status` en el frontmatter:

| status | Significa | Quién lo pone |
|---|---|---|
| `pending` | Esperando tu decisión | Kibo |
| `approved` | Aprobada: Kibo puede ejecutar **exactamente** lo escrito | tú (o Kibo citando tu "sí") |
| `rejected` | Rechazada: Kibo no la repetirá | tú |
| `applied` | Ejecutada; el resultado está enlazado en `## Result` | Kibo |

Tipos (`kind`):
- `research`: búsqueda en internet. Lleva consultas exactas, sitios permitidos y límite de páginas. **Kibo nunca busca en internet sin una de estas aprobada.**
- `skill`: skill nueva o cambio en una existente.
- `plan`: un plan con pasos, responsables y briefings («planifica …»). Se aprueba paso a paso en la terminal; la nota guarda lo aprobado y el resultado.
- `preference`: línea nueva para `wiki/preferences.md`.
- `system`: cambio en `AGENTS.md`, `sistema/` o el motor de Kibo.

Para aprobar: abre la nota en Obsidian y cambia `status` a `approved`, o díselo a Kibo en el chat. `kibo tool status` muestra las pendientes.
