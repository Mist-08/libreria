import io
import os
import shutil
import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission  # nuevo
from django.core.cache import cache  # nuevo
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.http import urlencode
from PIL import Image

from .models import Libro, Resena


class PruebasLibros(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lectora = get_user_model().objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        cls.resena = Resena.objects.create(
            libro=cls.libro,
            autor=cls.lectora,
            calificacion=5,
            comentario="Una obra maestra.",
        )

    def test_libro(self):
        self.assertEqual(str(self.libro), "Pedro Páramo")
        self.assertEqual(self.libro.autor, "Juan Rulfo")
        self.assertEqual(str(self.libro.precio), "189.00")
        self.assertEqual(self.libro.calificacion_promedio(), 5)

    def test_lista_libros(self):
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Pedro Páramo")
        self.assertTemplateUsed(respuesta, "libros/lista_libros.html")

    def test_detalle_libro(self):
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Juan Rulfo")
        self.assertContains(respuesta, "Una obra maestra.")
        self.assertContains(respuesta, "Inicia sesión")
        self.assertTemplateUsed(respuesta, "libros/detalle_libro.html")

    def test_libro_inexistente(self):
        respuesta = self.client.get("/libros/12345678-1234-1234-1234-123456789012/")
        self.assertEqual(respuesta.status_code, 404)

    def test_dos_resenas_del_mismo_lector_dan_integrity_error(self):  # reto 4.4
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Resena.objects.create(
                    libro=self.libro,
                    autor=self.lectora,
                    calificacion=3,
                    comentario="Otra vez.",
                )
        self.assertEqual(Resena.objects.count(), 1)


class PruebasResenas(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lector = get_user_model().objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.url = reverse("nueva_resena", args=[cls.libro.pk])
        cls.datos = {"calificacion": "4", "comentario": "Breve y extraña."}

    def test_sin_sesion_redirige_al_login(self):
        respuesta = self.client.post(self.url, self.datos)
        url_login = f"{reverse('account_login')}?{urlencode({'next': self.url})}"
        self.assertRedirects(respuesta, url_login)
        self.assertEqual(Resena.objects.count(), 0)

    def test_publicar_resena(self):
        self.client.force_login(self.lector)
        respuesta = self.client.post(self.url, self.datos)
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        resena = Resena.objects.get()
        self.assertEqual(resena.autor, self.lector)
        self.assertEqual(resena.libro, self.libro)
        self.assertEqual(resena.calificacion, 4)

    def test_solo_una_resena_por_lector(self):
        self.client.force_login(self.lector)
        self.client.post(self.url, self.datos)
        respuesta = self.client.post(self.url, self.datos)
        self.assertContains(respuesta, "Ya escribiste una reseña de este libro.")
        self.assertContains(respuesta, "(1 reseña)")  # nuevo
        self.assertEqual(Resena.objects.count(), 1)

    def test_get_no_permitido(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 405)


class PruebasEditarResena(TestCase):  # reto 4.4
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.autor = Usuario.objects.create_user(
            username="autor", email="autor@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.otro = Usuario.objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.resena = Resena.objects.create(
            libro=cls.libro, autor=cls.autor, calificacion=3, comentario="Me gustó."
        )
        cls.url = reverse("editar_resena", args=[cls.resena.pk])

    def test_el_autor_ve_el_boton_y_edita(self):
        self.client.force_login(self.autor)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Me gustó.")
        respuesta = self.client.post(
            self.url, {"calificacion": "5", "comentario": "Me encantó."}
        )
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.calificacion, 5)
        self.assertEqual(self.resena.comentario, "Me encantó.")

    def test_otro_lector_no_ve_el_boton_ni_edita(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url)
        respuesta = self.client.post(
            self.url, {"calificacion": "1", "comentario": "Cambio ajeno."}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.comentario, "Me gustó.")

    def test_sin_sesion_va_al_login(self):
        respuesta = self.client.get(self.url)
        url_login = f"{reverse('account_login')}?{urlencode({'next': self.url})}"
        self.assertRedirects(respuesta, url_login)


MEDIA_DE_PRUEBA = tempfile.mkdtemp()


def imagen_de_prueba(nombre="portada.jpg"):
    archivo = io.BytesIO()
    Image.new("RGB", (40, 60), "brown").save(archivo, "JPEG")
    return SimpleUploadedFile(nombre, archivo.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=MEDIA_DE_PRUEBA)
class PruebasPortadas(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.empleada = Usuario.objects.create_user(  # cambia
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        catalogo = Group.objects.create(name="Catálogo")  # nuevo
        catalogo.permissions.add(Permission.objects.get(codename="add_libro"))  # nuevo
        cls.empleada.groups.add(catalogo)  # nuevo
        cls.lector = Usuario.objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.url = reverse("nuevo_libro")
        cls.datos = {"titulo": "Balún Canán", "autor": "Rosario Castellanos", "precio": "199.00"}

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_DE_PRUEBA, ignore_errors=True)

    def test_sin_permiso_no_agrega_libros(self):  # cambia el nombre
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 403)

    def test_agregar_libro_con_portada(self):
        self.client.force_login(self.empleada)
        respuesta = self.client.post(self.url, {**self.datos, "portada": imagen_de_prueba()})
        libro = Libro.objects.get(titulo="Balún Canán")
        self.assertRedirects(respuesta, libro.get_absolute_url())
        self.assertTrue(libro.portada.name.startswith("portadas/"))
        respuesta = self.client.get(libro.get_absolute_url())
        self.assertContains(respuesta, libro.portada.url)

    def test_rechaza_archivo_que_no_es_imagen(self):
        self.client.force_login(self.empleada)
        falsa = SimpleUploadedFile("falsa.jpg", b"esto no es una imagen", content_type="image/jpeg")
        respuesta = self.client.post(self.url, {**self.datos, "portada": falsa})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Libro.objects.exists())

    def test_rechaza_portada_muy_grande(self):
        self.client.force_login(self.empleada)
        archivo = io.BytesIO()
        ruido = Image.frombytes("RGB", (1000, 1000), os.urandom(1000 * 1000 * 3))
        ruido.save(archivo, "PNG")
        grande = SimpleUploadedFile("grande.png", archivo.getvalue(), content_type="image/png")
        respuesta = self.client.post(self.url, {**self.datos, "portada": grande})
        self.assertContains(respuesta, "La portada no puede pesar más de 2 MB.")

    def test_libro_sin_portada_usa_imagen_generica(self):  # reto 4.5
        libro = Libro.objects.create(titulo="Sin tapa", autor="Anónimo", precio="99.00")
        for url in [reverse("lista_libros"), libro.get_absolute_url()]:
            with self.subTest(url=url):
                respuesta = self.client.get(url)
                self.assertContains(respuesta, "img/sin-portada")

    def test_miniatura_en_el_admin(self):  # reto 4.5
        admin_ = get_user_model().objects.create_superuser(
            username="jefa", email="jefa@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(admin_)
        libro = Libro.objects.create(
            titulo="Con tapa", autor="Alguien", precio="99.00", portada=imagen_de_prueba()
        )
        respuesta = self.client.get(reverse("admin:libros_libro_changelist"))
        self.assertContains(respuesta, f'src="{libro.portada.url}"')
        self.assertContains(respuesta, "Portada")


class PruebasPermisos(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.autora = Usuario.objects.create_user(
            username="autora", email="autora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.otro = Usuario.objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.moderadora = Usuario.objects.create_user(
            username="moderadora", email="moderadora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.moderadora.user_permissions.add(
            Permission.objects.get(codename="moderar_resenas")
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.resena = Resena.objects.create(
            libro=cls.libro, autor=cls.autora, calificacion=4, comentario="Breve y extraña."
        )
        cls.url = reverse("eliminar_resena", args=[cls.resena.pk])
        cls.url_editar = reverse("editar_resena", args=[cls.resena.pk])

    def test_anonimo_va_al_login(self):
        respuesta = self.client.get(reverse("nuevo_libro"))
        url_login = f"{reverse('account_login')}?{urlencode({'next': reverse('nuevo_libro')})}"
        self.assertRedirects(respuesta, url_login)

    def test_permiso_propio(self):
        self.assertTrue(self.moderadora.has_perm("libros.moderar_resenas"))
        self.assertFalse(self.otro.has_perm("libros.moderar_resenas"))

    def test_otro_lector_no_ve_ni_puede_eliminar(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url)
        respuesta = self.client.post(self.url)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTemplateUsed(respuesta, "403.html")
        self.assertTrue(Resena.objects.exists())

    def test_la_autora_elimina_su_resena(self):
        self.client.force_login(self.autora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)
        respuesta = self.client.post(self.url, follow=True)
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.assertContains(respuesta, "Se eliminó la reseña.")
        self.assertFalse(Resena.objects.exists())

    def test_la_moderadora_elimina_cualquier_resena(self):
        self.client.force_login(self.moderadora)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Breve y extraña.")
        self.client.post(self.url)
        self.assertFalse(Resena.objects.exists())

    # Reto 4.6: los tres casos de las reseñas (autor, moderador y otro lector)
    def test_autora_edita_y_ve_los_dos_botones(self):
        self.client.force_login(self.autora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url_editar)
        self.assertContains(respuesta, self.url)
        respuesta = self.client.post(
            self.url_editar, {"calificacion": "5", "comentario": "Mejor de lo que pensaba."}
        )
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.comentario, "Mejor de lo que pensaba.")

    def test_moderadora_elimina_pero_no_edita(self):
        self.client.force_login(self.moderadora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)
        self.assertNotContains(respuesta, self.url_editar)
        respuesta = self.client.post(
            self.url_editar, {"calificacion": "1", "comentario": "Editado por otra."}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.resena.refresh_from_db()
        self.assertEqual(self.resena.comentario, "Breve y extraña.")

    def test_otro_lector_no_edita(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.url_editar)
        self.assertEqual(respuesta.status_code, 403)


class PruebasLibrosConPermisos(TestCase):  # reto 4.6
    @classmethod
    def setUpTestData(cls):
        call_command("crear_grupos", stdout=io.StringIO())
        Usuario = get_user_model()
        cls.catalogo = Usuario.objects.create_user(
            username="pedro", email="pedro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.catalogo.groups.add(Group.objects.get(name="Catálogo"))
        cls.lector = Usuario.objects.create_user(
            username="lector", email="lector@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        Resena.objects.create(
            libro=cls.libro, autor=cls.lector, calificacion=4, comentario="Breve y extraña."
        )
        cls.url_editar = reverse("editar_libro", args=[cls.libro.pk])
        cls.url_eliminar = reverse("eliminar_libro", args=[cls.libro.pk])
        cls.datos = {"titulo": "Aura", "autor": "Carlos Fuentes", "precio": "175.00"}

    def test_catalogo_ve_los_botones(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url_editar)
        self.assertContains(respuesta, self.url_eliminar)
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertContains(respuesta, reverse("nuevo_libro"))

    def test_lector_no_ve_los_botones(self):
        self.client.force_login(self.lector)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertNotContains(respuesta, self.url_editar)
        self.assertNotContains(respuesta, self.url_eliminar)
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertNotContains(respuesta, reverse("nuevo_libro"))

    def test_catalogo_edita_un_libro(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.post(self.url_editar, self.datos, follow=True)
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.assertContains(respuesta, "Se guardaron los cambios del libro.")
        self.libro.refresh_from_db()
        self.assertEqual(str(self.libro.precio), "175.00")

    def test_lector_no_edita_ni_elimina(self):
        self.client.force_login(self.lector)
        for url in [self.url_editar, self.url_eliminar]:
            with self.subTest(url=url):
                respuesta = self.client.post(url, self.datos)
                self.assertEqual(respuesta.status_code, 403)
                self.assertTemplateUsed(respuesta, "403.html")
        self.assertTrue(Libro.objects.exists())

    def test_catalogo_elimina_un_libro_y_sus_resenas(self):
        self.client.force_login(self.catalogo)
        respuesta = self.client.get(self.url_eliminar)
        self.assertContains(respuesta, "También se eliminará 1 reseña.")
        respuesta = self.client.post(self.url_eliminar, follow=True)
        self.assertRedirects(respuesta, reverse("lista_libros"))
        self.assertContains(respuesta, "Se eliminó el libro.")
        self.assertFalse(Libro.objects.exists())
        self.assertFalse(Resena.objects.exists())


class PruebasCrearGrupos(TestCase):  # reto 4.6
    def test_crea_los_grupos_con_sus_permisos(self):
        salida = io.StringIO()
        call_command("crear_grupos", stdout=salida)
        catalogo = Group.objects.get(name="Catálogo")
        self.assertEqual(
            set(catalogo.permissions.values_list("codename", flat=True)),
            {"add_libro", "change_libro", "delete_libro", "view_libro"},
        )
        moderacion = Group.objects.get(name="Moderación")
        self.assertEqual(
            list(moderacion.permissions.values_list("codename", flat=True)),
            ["moderar_resenas"],
        )
        self.assertIn("Grupo Catálogo (creado)", salida.getvalue())

    def test_se_puede_ejecutar_dos_veces(self):
        call_command("crear_grupos", stdout=io.StringIO())
        salida = io.StringIO()
        call_command("crear_grupos", stdout=salida)
        self.assertEqual(Group.objects.count(), 2)
        self.assertIn("Grupo Moderación (ya existía): 1 permiso", salida.getvalue())


class PruebasBusqueda(TestCase):
    @classmethod
    def setUpTestData(cls):
        Libro.objects.create(titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00")
        Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.url = reverse("busqueda")

    def buscar(self, consulta, **otros):
        return self.client.get(self.url, {"q": consulta, **otros})

    def test_por_titulo_sin_acentos_ni_mayusculas(self):
        respuesta = self.buscar("PARAMO")
        self.assertContains(respuesta, "Pedro Páramo")
        self.assertNotContains(respuesta, "Aura")

    def test_por_autor(self):
        respuesta = self.buscar("fuentes")
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_sin_resultados(self):
        respuesta = self.buscar("Cervantes")
        self.assertContains(respuesta, "No encontramos libros con «Cervantes»")

    def test_consulta_vacia(self):
        respuesta = self.buscar("   ")
        self.assertContains(respuesta, "Escribe parte del título o del autor")
        self.assertEqual(len(respuesta.context["libros"]), 0)

    def test_la_consulta_se_escapa(self):
        respuesta = self.buscar("<b>hola</b>")
        self.assertContains(respuesta, "&lt;b&gt;hola&lt;/b&gt;")
        self.assertNotContains(respuesta, "<b>hola</b>")

    # Retos del tema 4.8
    def test_precio_maximo(self):
        respuesta = self.buscar("", max="170")
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_precio_maximo_con_consulta(self):
        respuesta = self.buscar("o", max="160")  # "o" está en los dos autores
        self.assertContains(respuesta, "Aura")
        self.assertNotContains(respuesta, "Pedro Páramo")

    def test_precio_maximo_invalido_se_ignora(self):
        for valor in ["", "abc", "-5", "NaN", "Infinity"]:
            with self.subTest(max=valor):
                respuesta = self.buscar("o", max=valor)
                self.assertEqual(respuesta.status_code, 200)
                self.assertIsNone(respuesta.context["precio_maximo"])
                self.assertContains(respuesta, "Aura")
                self.assertContains(respuesta, "Pedro Páramo")

    def test_paginacion_conserva_la_consulta(self):
        for numero in range(11):
            Libro.objects.create(
                titulo=f"Cuentos de Rulfo {numero:02d}", autor="Juan Rulfo", precio="99.00"
            )
        respuesta = self.buscar("rulfo", max="200")
        self.assertEqual(respuesta.context["paginator"].count, 12)
        self.assertEqual(len(respuesta.context["libros"]), 10)
        self.assertContains(respuesta, "?q=rulfo&amp;max=200&amp;page=2")
        respuesta = self.buscar("rulfo", max="200", page=2)
        self.assertEqual(len(respuesta.context["libros"]), 2)
        self.assertContains(respuesta, "?q=rulfo&amp;max=200&amp;page=1")
        self.assertNotContains(respuesta, "Aura")

    def test_buscador_en_la_barra(self):
        respuesta = self.client.get(reverse("lista_libros"))
        self.assertContains(respuesta, 'role="search"')
        self.assertContains(respuesta, f'action="{self.url}"')


class PruebasRendimiento(TestCase):  # nuevo
    @classmethod
    def setUpTestData(cls):
        cls.libro = Libro.objects.create(
            titulo="Pedro Páramo", autor="Juan Rulfo", precio="189.00"
        )
        for n in range(5):
            lector = get_user_model().objects.create_user(
                username=f"lector{n}",
                email=f"lector{n}@ejemplo.mx",
                password="Clave-segura-2026",
            )
            Resena.objects.create(
                libro=cls.libro, autor=lector, calificacion=4, comentario="Muy bueno."
            )

    def setUp(self):
        cache.clear()

    def test_detalle_con_consultas_fijas(self):
        with self.assertNumQueries(3):
            respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, "lector4")

    def test_lista_con_promedio_en_una_consulta(self):
        with self.assertNumQueries(1):
            respuesta = self.client.get(reverse("lista_libros"))
        self.assertContains(respuesta, "★ 4.0")

    def test_la_lista_sale_de_la_cache(self):
        self.client.get(reverse("lista_libros"))
        Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        with self.assertNumQueries(0):
            respuesta = self.client.get(reverse("lista_libros"))
        self.assertNotContains(respuesta, "Aura")
        cache.clear()
        self.assertContains(self.client.get(reverse("lista_libros")), "Aura")

    # Retos del tema 4.9
    def test_busqueda_con_estrellas_sin_n_mas_1(self):
        for n in range(4):
            Libro.objects.create(
                titulo=f"Cuentos de Rulfo {n}", autor="Juan Rulfo", precio="99.00"
            )
        # Con paginación son 2: el COUNT del paginador y los libros con su promedio.
        # Sin el annotate serían 2 + una por cada libro.
        with self.assertNumQueries(2):
            respuesta = self.client.get(reverse("busqueda"), {"q": "rulfo"})
        self.assertContains(respuesta, "★ 4.0", count=1)
        self.assertContains(respuesta, "Cuentos de Rulfo 3")

    def test_nueva_resena_borra_la_cache_de_la_lista(self):
        otro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        self.client.get(reverse("lista_libros"))  # la lista queda en caché sin estrellas para Aura
        self.client.force_login(get_user_model().objects.get(username="lector0"))
        self.client.post(
            reverse("nueva_resena", args=[otro.pk]),
            {"calificacion": 2, "comentario": "No me gustó."},
        )
        self.assertContains(self.client.get(reverse("lista_libros")), "★ 2.0")

    def test_nuevo_libro_borra_la_cache_de_la_lista(self):
        self.client.get(reverse("lista_libros"))
        empleada = get_user_model().objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        empleada.user_permissions.add(Permission.objects.get(codename="add_libro"))
        self.client.force_login(empleada)
        self.client.post(
            reverse("nuevo_libro"),
            {"titulo": "Aura", "autor": "Carlos Fuentes", "precio": "159.00"},
        )
        self.assertContains(self.client.get(reverse("lista_libros")), "Aura")

    def test_editar_y_eliminar_libro_borran_la_cache(self):
        empleada = get_user_model().objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        empleada.user_permissions.add(
            *Permission.objects.filter(codename__in=["change_libro", "delete_libro"])
        )
        self.client.force_login(empleada)
        self.client.get(reverse("lista_libros"))
        self.client.post(
            reverse("editar_libro", args=[self.libro.pk]),
            {"titulo": "Pedro Páramo", "autor": "Juan Rulfo", "precio": "199.00"},
        )
        self.assertContains(self.client.get(reverse("lista_libros")), "$199.00")
        self.client.post(reverse("eliminar_libro", args=[self.libro.pk]))
        self.assertContains(
            self.client.get(reverse("lista_libros")), "Todavía no hay libros."
        )


class PruebasPrecioMinimo(TestCase):  # reto 4.10
    """Hueco: un libro con precio 0 o negativo hacía fallar la compra en Stripe (error 500)."""

    def test_no_se_aceptan_precios_menores_a_diez(self):
        empleada = get_user_model().objects.create_user(
            username="empleada", email="empleada@ejemplo.mx", password="Clave-segura-2026"
        )
        empleada.user_permissions.add(Permission.objects.get(codename="add_libro"))
        self.client.force_login(empleada)
        for precio in ["0", "-5", "9.99"]:
            with self.subTest(precio=precio):
                respuesta = self.client.post(
                    reverse("nuevo_libro"),
                    {"titulo": "Aura", "autor": "Carlos Fuentes", "precio": precio},
                )
                self.assertContains(respuesta, "El precio mínimo es de $10.00")
        self.assertFalse(Libro.objects.exists())


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class PruebasCargarCatalogo(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def test_carga_libros_con_portada_sin_repetir(self):
        salida = io.StringIO()
        call_command("cargar_catalogo", stdout=salida)
        call_command("cargar_catalogo", stdout=salida)
        self.assertEqual(Libro.objects.count(), 6)
        self.assertEqual(Libro.objects.exclude(portada="").count(), 5)
        self.assertIn("Ya existía: Aura", salida.getvalue())
        libro = Libro.objects.get(titulo="Pedro Páramo")
        self.assertTrue(os.path.exists(libro.portada.path))
