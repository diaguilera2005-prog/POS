from django.urls import path
from . import views

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("", views.selector_caja, name="selector_caja"),
    path("caja/<int:caja_id>/abrir/", views.abrir_caja, name="abrir_caja"),
    path("sesion/<int:sesion_id>/cerrar/", views.cerrar_caja, name="cerrar_caja"),
    path("caja/<int:caja_id>/", views.pos_terminal, name="pos_terminal"),
    path("boleta/<int:venta_id>/", views.boleta_print, name="boleta_print"),
    path("inventario/", views.inventario, name="inventario"),
    path("reportes/", views.reportes, name="reportes"),
    path("cajeros/", views.registrar_cajero, name="registrar_cajero"),

]
