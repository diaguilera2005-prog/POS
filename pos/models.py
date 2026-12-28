# pos/models.py
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone


class Caja(models.Model):
    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=80)
    activa = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class SesionCaja(models.Model):
    caja = models.ForeignKey(Caja, on_delete=models.PROTECT, related_name="sesiones")
    cajero = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    monto_inicial = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    abierta_en = models.DateTimeField(default=timezone.now)
    cerrada_en = models.DateTimeField(null=True, blank=True)
    esta_abierta = models.BooleanField(default=True)

    class Meta:
        ordering = ["-abierta_en"]

    def __str__(self):
        estado = "ABIERTA" if self.esta_abierta else "CERRADA"
        return f"{self.caja.codigo} ({estado})"


class Producto(models.Model):
    sku = models.CharField(max_length=40, unique=True)
    nombre = models.CharField(max_length=150)
    precio_venta = models.DecimalField(max_digits=12, decimal_places=2)
    stock = models.IntegerField(default=0)
    stock_minimo = models.IntegerField(default=5)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.sku} - {self.nombre}"


class Venta(models.Model):
    class MedioPago(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        DEBITO = "DEBITO", "Débito"
        CREDITO = "CREDITO", "Crédito"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    numero_boleta = models.CharField(max_length=30, unique=True)
    sesion_caja = models.ForeignKey(SesionCaja, on_delete=models.PROTECT, related_name="ventas")
    caja = models.ForeignKey(Caja, on_delete=models.PROTECT, related_name="ventas")
    medio_pago = models.CharField(max_length=20, choices=MedioPago.choices)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada_en"]


class DetalleVenta(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name="detalles")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="detalles_venta")
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
