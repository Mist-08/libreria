from django.contrib import admin
from django.templatetags.static import static
from django.utils.html import format_html

from .models import Libro, Resena


class ResenaInline(admin.TabularInline):
    model = Resena
    extra = 0


@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    list_display = ["miniatura", "titulo", "autor", "precio"]  # reto 4.5
    inlines = [ResenaInline]

    @admin.display(description="Portada")
    def miniatura(self, obj):  # reto 4.5
        url = obj.portada.url if obj.portada else static("img/sin-portada.svg")
        return format_html('<img src="{}" width="30" height="45" alt="">', url)
