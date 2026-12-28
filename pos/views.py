# pos/views.py
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .models import Caja, DetalleVenta, Producto, SesionCaja, Venta
from .services import StockInsuficienteError, emitir_boleta
from django.contrib.auth import authenticate, login, logout


def login_view(request):
    if request.user.is_authenticated:
        return redirect("selector_caja")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            next_url = request.GET.get("next") or "selector_caja"
            return redirect(next_url)
        messages.error(request, "Usuario o contraseña incorrectos.")

    return render(request, "pos/login.html")


def logout_view(request):
    logout(request)
    return redirect("login")


@login_required
def selector_caja(request):
    cajas = Caja.objects.filter(activa=True).order_by("codigo")
    sesiones_abiertas = {
        s.caja_id: s for s in SesionCaja.objects.filter(esta_abierta=True).select_related("cajero")
    }
    filas = [{"caja": c, "sesion": sesiones_abiertas.get(c.id)} for c in cajas]
    return render(request, "pos/selector_caja.html", {"filas": filas})


@login_required
def abrir_caja(request, caja_id):
    caja = get_object_or_404(Caja, id=caja_id, activa=True)
    if request.method == "POST":
        monto_inicial = request.POST.get("monto_inicial", "0")
        SesionCaja.objects.filter(caja=caja, esta_abierta=True).update(
            esta_abierta=False, cerrada_en=timezone.now()
        )
        SesionCaja.objects.create(
            caja=caja,
            cajero=request.user,
            monto_inicial=monto_inicial or 0,
            esta_abierta=True,
        )
        messages.success(request, f"{caja} abierta correctamente.")
        return redirect("pos_terminal", caja_id=caja.id)
    return redirect("selector_caja")


@login_required
def cerrar_caja(request, sesion_id):
    sesion = get_object_or_404(SesionCaja, id=sesion_id, esta_abierta=True)
    if request.method == "POST":
        sesion.esta_abierta = False
        sesion.cerrada_en = timezone.now()
        sesion.save(update_fields=["esta_abierta", "cerrada_en"])
        messages.info(request, f"Sesión de {sesion.caja} cerrada.")
    return redirect("selector_caja")


@login_required
def pos_terminal(request, caja_id):
    caja = get_object_or_404(Caja, id=caja_id, activa=True)
    sesion = SesionCaja.objects.filter(caja=caja, esta_abierta=True).first()
    if not sesion:
        messages.warning(request, "Debes abrir la caja antes de vender.")
        return redirect("selector_caja")

    productos = Producto.objects.filter(activo=True, stock__gt=0)

    if request.method == "POST":
        medio_pago = request.POST.get("medio_pago", Venta.MedioPago.EFECTIVO)
        raw_items = request.POST.get("items_json", "[]")
        try:
            items = json.loads(raw_items)
            venta = emitir_boleta(sesion_caja=sesion, items=items, medio_pago=medio_pago)
            messages.success(request, f"Boleta {venta.numero_boleta} emitida.")
            return redirect("boleta_print", venta_id=venta.id)
        except (json.JSONDecodeError, StockInsuficienteError, ValueError) as exc:
            messages.error(request, str(exc))

    return render(
        request,
        "pos/pos_terminal.html",
        {
            "caja": caja,
            "sesion": sesion,
            "productos": productos,
            "medios_pago": Venta.MedioPago.choices,
        },
    )


@login_required
def boleta_print(request, venta_id):
    venta = get_object_or_404(
        Venta.objects.select_related("caja", "sesion_caja__cajero").prefetch_related("detalles__producto"),
        id=venta_id,
    )
    return render(request, "pos/boleta_print.html", {"venta": venta})


@login_required
def inventario(request):
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "crear":
            Producto.objects.create(
                sku=request.POST["sku"].strip().upper(),
                nombre=request.POST["nombre"].strip(),
                precio_venta=request.POST["precio_venta"],
                stock=int(request.POST["stock"]),
                stock_minimo=int(request.POST.get("stock_minimo", 5)),
            )
            messages.success(request, "Producto agregado al inventario.")
        elif accion == "ajustar":
            prod = get_object_or_404(Producto, id=request.POST["producto_id"])
            delta = int(request.POST["delta"])
            prod.stock = max(0, prod.stock + delta)
            prod.save(update_fields=["stock"])
            messages.success(request, f"Stock actualizado para {prod.nombre}.")
        return redirect("inventario")

    productos = Producto.objects.all()
    bajo_stock = productos.filter(activo=True, stock__lte=F("stock_minimo")).count()
    return render(request, "pos/inventario.html", {"productos": productos, "bajo_stock": bajo_stock})


@login_required
def reportes(request):
    ventas_por_caja = (
        Venta.objects.values("caja__codigo", "caja__nombre")
        .annotate(total_ventas=Sum("total"), cantidad_boletas=Sum("detalles__cantidad"))
        .order_by("caja__codigo")
    )
    vendidos_producto = (
        DetalleVenta.objects.values("producto__sku", "producto__nombre")
        .annotate(unidades_vendidas=Sum("cantidad"), ingresos=Sum("subtotal"))
        .order_by("-unidades_vendidas")
    )
    ultimas_ventas = Venta.objects.select_related("caja")[:30]
    return render(
        request,
        "pos/reportes.html",
        {
            "ventas_por_caja": ventas_por_caja,
            "vendidos_producto": vendidos_producto,
            "ultimas_ventas": ultimas_ventas,
        },
    )
