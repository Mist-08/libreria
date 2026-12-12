from decimal import Decimal, InvalidOperation

from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
    UserPassesTestMixin,
)
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q  # nuevo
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


class VistaListaLibros(ListView):
    model = Libro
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
        libros = Libro.objects.all()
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
        return context

    def form_valid(self, form):
        if self.libro.resenas.filter(autor=self.request.user).exists():
            form.add_error(None, "Ya escribiste una reseña de este libro.")
            return self.form_invalid(form)
        form.instance.libro = self.libro
        form.instance.autor = self.request.user
        return super().form_valid(form)


class VistaNuevoLibro(PermissionRequiredMixin, CreateView):  # cambia
    model = Libro
    fields = ["titulo", "autor", "precio", "portada"]
    template_name = "libros/nuevo_libro.html"
    permission_required = "libros.add_libro"  # nuevo


class VistaEditarLibro(  # reto 4.6
    PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = Libro
    fields = ["titulo", "autor", "precio", "portada"]
    template_name = "libros/editar_libro.html"
    permission_required = "libros.change_libro"
    success_message = "Se guardaron los cambios del libro."


class VistaEliminarLibro(  # reto 4.6
    PermissionRequiredMixin, SuccessMessageMixin, DeleteView
):
    model = Libro
    template_name = "libros/eliminar_libro.html"
    permission_required = "libros.delete_libro"
    success_url = reverse_lazy("lista_libros")
    success_message = "Se eliminó el libro."


class VistaEditarResena(LoginRequiredMixin, UserPassesTestMixin, UpdateView):  # reto 4.4
    model = Resena
    form_class = FormularioResena
    template_name = "libros/editar_resena.html"

    def test_func(self):
        # Solo el autor edita; el moderador puede eliminar, pero no editar (reto 4.6)
        return self.get_object().autor == self.request.user


class VistaEliminarResena(  # nuevo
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
