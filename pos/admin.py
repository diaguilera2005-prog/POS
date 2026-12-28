# pos/admin.py
from django.contrib import admin
from .models import Caja, DetalleVenta, Producto, SesionCaja, Venta

admin.site.register([Caja, SesionCaja, Producto, Venta, DetalleVenta])
