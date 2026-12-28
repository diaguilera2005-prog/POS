# pos/services.py
from decimal import Decimal
from django.db import transaction
from .models import DetalleVenta, Producto, SesionCaja, Venta


class StockInsuficienteError(Exception):
    pass


@transaction.atomic
def emitir_boleta(*, sesion_caja: SesionCaja, items: list[dict], medio_pago: str) -> Venta:
    """
    items: [{"producto_id": int, "cantidad": int}, ...]
    """
    if not sesion_caja.esta_abierta:
        raise ValueError("La sesión de caja está cerrada.")
    if not items:
        raise ValueError("Debes agregar al menos un producto a la boleta.")

    ids_ordenados = sorted(set(i["producto_id"] for i in items))
    productos_map = {
        p.id: p for p in Producto.objects.select_for_update().filter(id__in=ids_ordenados, activo=True)
    }

    cantidades_por_producto = {}
    for item in items:
        pid = int(item["producto_id"])
        cant = int(item["cantidad"])
        if cant <= 0:
            raise ValueError("La cantidad debe ser mayor que cero.")
        cantidades_por_producto[pid] = cantidades_por_producto.get(pid, 0) + cant

    for pid, cant in cantidades_por_producto.items():
        prod = productos_map.get(pid)
        if not prod:
            raise ValueError(f"Producto {pid} no encontrado o inactivo.")
        if prod.stock < cant:
            raise StockInsuficienteError(f"Stock insuficiente para {prod.nombre} (disponible: {prod.stock}).")

    caja = sesion_caja.caja
    correlativo = Venta.objects.select_for_update().filter(caja=caja).count() + 1
    numero_boleta = f"B-{caja.codigo}-{correlativo:06d}"

    venta = Venta.objects.create(
        numero_boleta=numero_boleta,
        sesion_caja=sesion_caja,
        caja=caja,
        medio_pago=medio_pago,
        total=Decimal("0.00"),
    )

    total_venta = Decimal("0.00")
    for pid, cant in cantidades_por_producto.items():
        prod = productos_map[pid]
        subtotal = prod.precio_venta * cant
        prod.stock -= cant
        prod.save(update_fields=["stock"])

        DetalleVenta.objects.create(
            venta=venta,
            producto=prod,
            cantidad=cant,
            precio_unitario=prod.precio_venta,
            subtotal=subtotal,
        )
        total_venta += subtotal

    venta.total = total_venta
    venta.save(update_fields=["total"])
    return venta
