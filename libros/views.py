from decimal import Decimal, InvalidOperation

from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
    UserPassesTestMixin,
)
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache  # reto 4.9
from django.core.cache.utils import make_template_fragment_key  # reto 4.9
from django.db.models import Avg, Count, Q  # cambia
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from .forms import FormularioResena
from .models import Libro, Resena


def datos_de_resenas(libro):  # nuevo
    return {
        "resenas": libro.resenas.select_related("autor"),
        "estadisticas": libro.resenas.aggregate(
            promedio=Avg("calificacion"), total=Count("id")
        ),
    }


def borrar_cache_lista():  # reto 4.9
    """Borra el fragmento de la lista para que los cambios se vean de inmediato."""
    cache.delete(make_template_fragment_key("lista_libros"))


class BorraCacheListaMixin:  # reto 4.9
    """Después de crear, cambiar o eliminar, la lista en caché ya no sirve."""

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        borrar_cache_lista()
        return respuesta


class VistaListaLibros(ListView):
    queryset = Libro.objects.order_by("titulo").annotate(  # cambia
        promedio=Avg("resenas__calificacion")
    )
    context_object_name = "libros"
    template_name = "libros/lista_libros.html"


class VistaBusqueda(ListView):  # nuevo
    context_object_name = "libros"
    template_name = "libros/busqueda.html"
    paginate_by = 10  # reto 4.8

    def precio_maximo(self):  # reto 4.8
        """El precio máximo de ?max=, o None si no viene o no es un número válido."""
        try:
            maximo = Decimal(self.request.GET.get("max", "").strip())
        except InvalidOperation:
            return None
        return maximo if maximo.is_finite() and maximo >= 0 else None

    def get_queryset(self):
        self.consulta = self.request.GET.get("q", "").strip()
        self.maximo = self.precio_maximo()
        if not self.consulta and self.maximo is None:
            return Libro.objects.none()
        libros = Libro.objects.order_by("titulo").annotate(  # reto 4.9
            promedio=Avg("resenas__calificacion")
        )
        if self.consulta:
            libros = libros.filter(
                Q(titulo__unaccent__icontains=self.consulta)
                | Q(autor__unaccent__icontains=self.consulta)
            )
        if self.maximo is not None:
            libros = libros.filter(precio__lte=self.maximo)
        return libros

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["consulta"] = self.consulta
        context["precio_maximo"] = self.maximo
        return context


class VistaDetalleLibro(DetailView):
    model = Libro
    context_object_name = "libro"
    template_name = "libros/detalle_libro.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["ya_reseno"] = (
            self.request.user.is_authenticated
            and self.object.resenas.filter(autor=self.request.user).exists()
        )
        context["form"] = FormularioResena()
        context.update(datos_de_resenas(self.object))  # nuevo
        context["ya_lo_compro"] = (  # reto 4.7
            self.request.user.is_authenticated
            and self.object.ordenes.filter(
                comprador=self.request.user, estado="pagada"
            ).exists()
        )
        return context


class VistaNuevaResena(LoginRequiredMixin, CreateView):
    model = Resena
    form_class = FormularioResena
    template_name = "libros/detalle_libro.html"
    http_method_names = ["post"]

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.libro = get_object_or_404(Libro, pk=kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["libro"] = self.libro
        context.update(datos_de_resenas(self.libro))  # nuevo
        return context

    def form_valid(self, form):
        if self.libro.resenas.filter(autor=self.request.user).exists():
            form.add_error(None, "Ya escribiste una reseña de este libro.")
            return self.form_invalid(form)
        form.instance.libro = self.libro
        form.instance.autor = self.request.user
        respuesta = super().form_valid(form)
        borrar_cache_lista()  # reto 4.9
        return respuesta


class VistaNuevoLibro(BorraCacheListaMixin, PermissionRequiredMixin, CreateView):  # cambia
    model = Libro
    fields = ["titulo", "autor", "precio", "portada"]
    template_name = "libros/nuevo_libro.html"
    permission_required = "libros.add_libro"  # nuevo


class VistaEditarLibro(  # reto 4.6
    BorraCacheListaMixin,
    PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = Libro
    fields = ["titulo", "autor", "precio", "portada"]
    template_name = "libros/editar_libro.html"
    permission_required = "libros.change_libro"
    success_message = "Se guardaron los cambios del libro."


class VistaEliminarLibro(  # reto 4.6
    BorraCacheListaMixin,
    PermissionRequiredMixin, SuccessMessageMixin, DeleteView
):
    model = Libro
    template_name = "libros/eliminar_libro.html"
    permission_required = "libros.delete_libro"
    success_url = reverse_lazy("lista_libros")
    success_message = "Se eliminó el libro."


class VistaEditarResena(  # reto 4.4
    BorraCacheListaMixin, LoginRequiredMixin, UserPassesTestMixin, UpdateView
):
    model = Resena
    form_class = FormularioResena
    template_name = "libros/editar_resena.html"

    def test_func(self):
        # Solo el autor edita; el moderador puede eliminar, pero no editar (reto 4.6)
        return self.get_object().autor == self.request.user


class VistaEliminarResena(  # nuevo
    BorraCacheListaMixin,
    LoginRequiredMixin, UserPassesTestMixin, SuccessMessageMixin, DeleteView
):
    model = Resena
    template_name = "libros/eliminar_resena.html"
    success_message = "Se eliminó la reseña."

    def test_func(self):
        usuario = self.request.user
        return self.get_object().autor == usuario or usuario.has_perm(
            "libros.moderar_resenas"
        )

    def get_success_url(self):
        return self.object.libro.get_absolute_url()
