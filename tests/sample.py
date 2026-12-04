"""A sample folder for the tests: three Django exercise statements and a zipped solution, all made up here.

    python tests/sample.py <dir>    writes it to <dir>/Ejercicios Django (for trying Kibo by hand)
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

EXERCISES = {
    "Ejercicio Django 1.docx": [
        "# Ejercicio Django 1: catálogo de vinos",
        "Construye una aplicación web con Django para gestionar un catálogo de vinos.",
        "Modelo de datos: Vino (nombre, precio, año, país, tipos de uva), Pais (nombre) y TipoUva (nombre). "
        "Un vino tiene un país y uno o varios tipos de uva.",
        "Apartado 1: define los modelos y carga los datos del archivo vinos.csv con un comando de gestión.",
        "Apartado 2: lista los vinos de un país elegido en un formulario, ordenados por precio.",
        "Apartado 3: muestra los cinco vinos más caros de cada tipo de uva.",
    ],
    "Ejercicio Django 2.docx": [
        "# Ejercicio Django 2: recomendador de películas",
        "Construye una web que recomiende películas a los usuarios a partir de sus puntuaciones.",
        "Modelo de datos: Usuario (edad, sexo, ocupación, código postal), Pelicula (título, fecha de estreno, "
        "categorías), Categoria y Puntuacion (usuario, película y una nota de 1 a 5).",
        "Carga de datos: importa los usuarios, las películas y las puntuaciones desde archivos de texto; solo "
        "pueden hacerlo los usuarios autenticados.",
        "Funcionalidades: listado de usuarios agrupados por ocupación, las 20 películas mejor puntuadas con al menos "
        "50 votos, búsqueda de películas por año y el historial de puntuaciones de un usuario.",
    ],
    "Ejercicio Django.docx": [
        "# Ejercicio Django: recetario",
        "Construye un recetario: recetas con ingredientes, tiempo de preparación y dificultad.",
    ],
}


def make(dst: Path, name: str = "Ejercicios Django") -> Path:
    import docx
    root = dst / name
    root.mkdir(parents=True, exist_ok=True)
    for file, paras in EXERCISES.items():
        d = docx.Document()
        for p in paras:
            d.add_heading(p[2:], 1) if p.startswith("# ") else d.add_paragraph(p)
        d.save(root / file)
    with zipfile.ZipFile(root / "Solución Ejercicio Django 2.zip", "w") as z:
        z.writestr("EjercicioDjango2/main/models.py", "class Pelicula(models.Model):\n    titulo = 1\n")
        z.writestr("EjercicioDjango2/.env", "SECRET=1")
    return root


if __name__ == "__main__":
    print(make(Path(sys.argv[1] if len(sys.argv) > 1 else ".").expanduser()))
