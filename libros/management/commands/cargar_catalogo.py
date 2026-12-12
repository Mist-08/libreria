from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand

from libros.models import Libro

DATOS = Path(__file__).resolve().parent.parent.parent / "datos" / "portadas"

CATALOGO = [
    ("Aura", "Carlos Fuentes", "159.00", "aura.jpg"),
    ("Balún Canán", "Rosario Castellanos", "199.00", "balun-canan.jpg"),
    ("Como agua para chocolate", "Laura Esquivel", "229.00", "como-agua-para-chocolate.jpg"),
    ("El laberinto de la soledad", "Octavio Paz", "249.00", "el-laberinto-de-la-soledad.jpg"),
    ("Pedro Páramo", "Juan Rulfo", "189.00", "pedro-paramo.jpg"),
    ("La región más transparente", "Carlos Fuentes", "279.00", ""),
]


class Command(BaseCommand):
    help = "Carga los libros iniciales del catálogo con sus portadas (no repite los que ya existen)."

    def handle(self, *args, **options):
        for titulo, autor, precio, portada in CATALOGO:
            if Libro.objects.filter(titulo=titulo).exists():
                self.stdout.write(f"Ya existía: {titulo}")
                continue
            libro = Libro(titulo=titulo, autor=autor, precio=precio)
            if portada:
                with open(DATOS / portada, "rb") as archivo:
                    # save() del archivo guarda la imagen en MEDIA_ROOT y el libro en la base.
                    libro.portada.save(portada, File(archivo), save=False)
            libro.full_clean()
            libro.save()
            self.stdout.write(self.style.SUCCESS(f"Creado: {titulo}"))
        self.stdout.write(f"Libros en el catálogo: {Libro.objects.count()}")
