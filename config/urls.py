"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
"""

from django.conf import settings  # nuevo
from django.conf.urls.static import static  # nuevo
from django.contrib import admin
from django.urls import path, include  # nuevo

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),  # cambia
    path("cuentas/", include("allauth.urls")),  # nuevo
    path("libros/", include("libros.urls")),  # nuevo
    path("ordenes/", include("ordenes.urls")),  # nuevo
    path("", include("paginas.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)  # nuevo

if "debug_toolbar" in settings.INSTALLED_APPS:  # nuevo
    from debug_toolbar.toolbar import debug_toolbar_urls  # nuevo

    urlpatterns += debug_toolbar_urls()  # nuevo
