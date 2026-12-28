# pos/views.py
import hmac
import json
import os
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .models import Caja, DetalleVenta, Producto, SesionCaja, Venta
from .services import StockInsuficienteError, emitir_boleta

User = get_user_model()


def es_admin(user):
    return user.is_authenticated and user.is_staff


def login_view(request):
    if request.user.is_authenticated:
        return redirect("selector_caja")

    if request.method == "POST":
        accion = request.POST.get("accion", "login")

        if accion == "registrar_cajero":
            username = request.POST.get("nuevo_username", "").strip()
            password = request.POST.get("nueva_password", "")
            clave_admin = request.POST.get("clave_admin", "")

            clave_maestra = os.environ.get("ADMIN_REGISTRO_KEY", "")
            autorizado_por_clave = bool(clave_maestra) and hmac.compare_digest(
                clave_admin, clave_maestra
            )

            admin_user = None
            if not autorizado_por_clave:
                candidatos = (
                    User.objects.filter(is_active=True, is_staff=True)
                    | User.objects.filter(is_active=True, is_superuser=True)
                )
                for admin in candidatos.distinct():
                    if admin.check_password(clave_admin):
                        admin_user = admin
                        break

            if not autorizado_por_clave and admin_user is None:
                messages.error(
                    request, "Clave de administrador incorrecta. No se creó el cajero."
                )
                return redirect("login")

            if not username or len(password) < 6:
                messages.error(
                    request,
                    "Ingresa un usuario válido y una contraseña de al menos 6 caracteres.",
                )
                return redirect("login")

            if User.objects.filter(username__iexact=username).exists():
                messages.error(request, "Ese nombre de usuario ya existe.")
                return redirect("login")

            User.objects.create_user(
                username=username,
                password=password,
                is_staff=False,
                is_superuser=False,
                is_active=True,
            )
            messages.success(
                request, f"Cajero '{username}' creado. Ya puede iniciar sesión."
            )
            return redirect("login")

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
@user_passes_test(es_admin, login_url="selector_caja")
def registrar_cajero(request):
    if request.method == "POST":
        accion = request.POST.get("accion", "crear")

        if accion == "toggle":
            cajero = get_object_or_404(
                User,
                id=request.POST.get("user_id"),
                is_superuser=False,
                is_staff=False,
            )
            cajero.is_active = not cajero.is_active
            cajero.save(update_fields=["is_active"])
            estado = "activada" if cajero.is_active else "desactivada"
            messages.info(request, f"Cuenta de {cajero.username} {estado}.")
            return redirect("registrar_cajero")

        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        clave_admin = request.POST.get("clave_admin", "")

        if not request.user.check_password(clave_admin):
            messages.error(
                request, "Clave de administrador incorrecta. No se creó el cajero."
            )
            return redirect("registrar_cajero")

        if not username or len(password) < 6:
            messages.error(
                request,
                "Ingresa un usuario válido y una contraseña de al menos 6 caracteres.",
            )
            return redirect("registrar_cajero")

        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, "Ese nombre de usuario ya existe.")
            return redirect("registrar_cajero")

        User.objects.create_user(
            username=username,
            password=password,
            is_staff=False,
            is_superuser=False,
            is_active=True,
        )
        messages.success(request, f"Cajero '{username}' registrado correctamente.")
        return redirect("registrar_cajero")

    cajeros = User.objects.filter(is_superuser=False, is_staff=False).order_by("username")
    return render(request, "pos/registrar_cajero.html", {"cajeros": cajeros})


@login_required
def selector_caja(request):
    if request.method == "POST" and request.POST.get("accion") == "crear_cajas_base":
        for codigo, nombre in [
            ("CAJA-1", "Caja Principal"),
            ("CAJA-2", "Caja Secundaria"),
        ]:
            Caja.objects.get_or_create(
                codigo=codigo, defaults={"nombre": nombre, "activa": True}
            )
        messages.success(request, "Cajas CAJA-1 y CAJA-2 creadas.")
        return redirect("selector_caja")

    cajas = Caja.objects.filter(activa=True).order_by("codigo")
    sesiones_abiertas = {
        s.caja_id: s
        for s in SesionCaja.objects.filter(esta_abierta=True).select_related("cajero")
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
        Venta.objects.select_related("caja", "sesion_caja__cajero").prefetch_related(
            "detalles__producto"
        ),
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
    return render(
        request,
        "pos/inventario.html",
        {"productos": productos, "bajo_stock": bajo_stock},
    )


@login_required
def reportes(request):
    ventas_por_caja = (
        Venta.objects.values("caja__codigo", "caja__nombre")
        .annotate(
            total_ventas=Sum("total"), cantidad_boletas=Sum("detalles__cantidad")
        )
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
