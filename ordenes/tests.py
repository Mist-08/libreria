import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.http import urlencode

from libros.models import Libro

from .models import Orden

SECRETO_DE_PRUEBA = "whsec_prueba"


def firmar(cuerpo, secreto=SECRETO_DE_PRUEBA):
    marca = int(time.time())
    firma = hmac.new(
        secreto.encode(), f"{marca}.{cuerpo}".encode(), hashlib.sha256
    ).hexdigest()
    return f"t={marca},v1={firma}"


@override_settings(STRIPE_SECRET_KEY="sk_test_prueba", STRIPE_WEBHOOK_SECRET=SECRETO_DE_PRUEBA)
class PruebasOrdenes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lectora = get_user_model().objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.url = reverse("comprar_libro", args=[cls.libro.pk])

    def test_comprar_requiere_sesion(self):
        respuesta = self.client.post(self.url)
        url_login = f"{reverse('account_login')}?{urlencode({'next': self.url})}"
        self.assertRedirects(respuesta, url_login)
        self.assertFalse(Orden.objects.exists())

    @patch("ordenes.views.cliente_stripe")
    def test_comprar_crea_orden_y_redirige_a_stripe(self, cliente_stripe):
        crear = cliente_stripe.return_value.v1.checkout.sessions.create
        crear.return_value = SimpleNamespace(
            id="cs_test_123", url="https://checkout.stripe.com/c/pay/cs_test_123"
        )
        self.client.force_login(self.lectora)
        respuesta = self.client.post(self.url)
        self.assertRedirects(
            respuesta, "https://checkout.stripe.com/c/pay/cs_test_123",
            fetch_redirect_response=False,
        )
        orden = Orden.objects.get()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)
        self.assertEqual(orden.sesion_stripe, "cs_test_123")
        parametros = crear.call_args.kwargs["params"]
        self.assertEqual(parametros["line_items"][0]["price_data"]["unit_amount"], 15900)
        self.assertEqual(parametros["client_reference_id"], str(orden.id))

    def crear_orden(self):
        return Orden.objects.create(
            comprador=self.lectora, libro=self.libro, precio="159.00",
            sesion_stripe="cs_test_123",
        )

    def enviar_evento(self, cuerpo, firma):
        return self.client.post(
            reverse("webhook_stripe"), cuerpo,
            content_type="application/json", headers={"Stripe-Signature": firma},
        )

    def evento_pagado(self):
        return json.dumps({
            "id": "evt_prueba",
            "object": "event",
            "type": "checkout.session.completed",
            "data": {"object": {
                "object": "checkout.session",
                "id": "cs_test_123",
                "payment_status": "paid",
            }},
        })

    def test_webhook_marca_la_orden_como_pagada(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        respuesta = self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(respuesta.status_code, 200)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PAGADA)
        self.assertIsNotNone(orden.fecha_pago)

    def test_webhook_rechaza_firma_falsa(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        respuesta = self.enviar_evento(cuerpo, firmar(cuerpo, "whsec_otro"))
        self.assertEqual(respuesta.status_code, 400)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)

    def test_webhook_repetido_no_cambia_la_fecha(self):
        orden = self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        orden.refresh_from_db()
        primera_fecha = orden.fecha_pago
        self.enviar_evento(cuerpo, firmar(cuerpo))
        orden.refresh_from_db()
        self.assertEqual(orden.fecha_pago, primera_fecha)

    def test_mis_compras_solo_muestra_las_propias(self):
        self.crear_orden()
        otro = get_user_model().objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(otro)
        respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Todavía no has comprado ningún libro.")
        self.client.force_login(self.lectora)
        respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Aura")

    # Retos del tema 4.7
    def test_correo_de_confirmacion_al_pagar(self):
        self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["lectora@ejemplo.mx"])
        self.assertEqual(correo.subject, "Gracias por tu compra: Aura")
        self.assertIn("$159.00", correo.body)
        self.assertIn("¡Gracias por tu compra!", correo.alternatives[0][0])

    def test_evento_repetido_no_envia_otro_correo(self):
        self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.enviar_evento(cuerpo, firmar(cuerpo))
        self.assertEqual(len(mail.outbox), 1)

    def test_firma_falsa_no_envia_correo(self):
        self.crear_orden()
        cuerpo = self.evento_pagado()
        self.enviar_evento(cuerpo, firmar(cuerpo, "whsec_otro"))
        self.assertEqual(mail.outbox, [])

    def test_ya_lo_compraste_en_el_detalle(self):
        orden = self.crear_orden()
        self.client.force_login(self.lectora)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)  # pendiente: todavía puede comprar
        self.assertNotContains(respuesta, "Ya lo compraste")
        orden.estado = Orden.Estado.PAGADA
        orden.save()
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, "Ya lo compraste")
        self.assertNotContains(respuesta, self.url)

    def test_otro_lector_si_ve_el_boton_comprar(self):
        orden = self.crear_orden()
        orden.estado = Orden.Estado.PAGADA
        orden.save()
        otro = get_user_model().objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        self.client.force_login(otro)
        respuesta = self.client.get(self.libro.get_absolute_url())
        self.assertContains(respuesta, self.url)
        self.assertNotContains(respuesta, "Ya lo compraste")

    def test_pago_no_completado_deja_la_orden_pendiente(self):
        # Como pasa con una tarjeta rechazada: Stripe no envía el evento de pago.
        orden = self.crear_orden()
        self.client.force_login(self.lectora)
        respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Pendiente")
        orden.refresh_from_db()
        self.assertEqual(orden.estado, Orden.Estado.PENDIENTE)


class PruebasRendimientoOrdenes(TestCase):  # reto 4.9
    def test_mis_compras_con_consultas_fijas(self):
        lectora = get_user_model().objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        for n in range(3):
            libro = Libro.objects.create(titulo=f"Libro {n}", autor="Autora", precio="100.00")
            Orden.objects.create(comprador=lectora, libro=libro, precio="100.00")
        self.client.force_login(lectora)
        # Sesión, usuario y órdenes con su libro (JOIN). Sin select_related serían 3 + 3.
        with self.assertNumQueries(3):
            respuesta = self.client.get(reverse("mis_ordenes"))
        self.assertContains(respuesta, "Libro 2")


@override_settings(STRIPE_SECRET_KEY="sk_test_prueba", STRIPE_WEBHOOK_SECRET=SECRETO_DE_PRUEBA)
class PruebasRevisionDeVistas(TestCase):  # reto 4.10
    """Huecos encontrados al revisar las vistas, y comprobaciones de las que ya estaban bien."""

    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.lectora = Usuario.objects.create_user(
            username="lectora", email="lectora@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.otro = Usuario.objects.create_user(
            username="otro", email="otro@ejemplo.mx", password="Clave-segura-2026"
        )
        cls.libro = Libro.objects.create(titulo="Aura", autor="Carlos Fuentes", precio="159.00")
        cls.orden = Orden.objects.create(
            comprador=cls.lectora, libro=cls.libro, precio="159.00",
            sesion_stripe="cs_test_lectora", estado=Orden.Estado.PAGADA,
        )

    @patch("ordenes.views.cliente_stripe")
    def test_no_se_puede_comprar_dos_veces_el_mismo_libro(self, cliente_stripe):
        # Hueco: el botón se ocultaba, pero un POST a mano creaba otra orden y otro cobro.
        self.client.force_login(self.lectora)
        respuesta = self.client.post(reverse("comprar_libro", args=[self.libro.pk]))
        self.assertRedirects(respuesta, self.libro.get_absolute_url())
        self.assertEqual(Orden.objects.count(), 1)
        cliente_stripe.assert_not_called()

    def test_exito_no_muestra_la_orden_de_otro(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(reverse("orden_exito"), {"session_id": "cs_test_lectora"})
        self.assertIsNone(respuesta.context["orden"])
        self.assertNotContains(respuesta, "Recibimos tu pago")

    def test_paginas_de_ordenes_exigen_sesion(self):
        for url in [reverse("mis_ordenes"), reverse("orden_exito")]:
            with self.subTest(url=url):
                respuesta = self.client.get(url)
                self.assertEqual(respuesta.status_code, 302)
                self.assertIn(reverse("account_login"), respuesta.url)

    def test_comprar_no_acepta_get(self):
        self.client.force_login(self.otro)
        respuesta = self.client.get(reverse("comprar_libro", args=[self.libro.pk]))
        self.assertEqual(respuesta.status_code, 405)

    def test_webhook_sin_firma(self):
        respuesta = self.client.post(
            reverse("webhook_stripe"), "{}", content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 400)
