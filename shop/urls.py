from django.conf import settings
from django.urls import path, re_path
from django.views.static import serve

from . import views

urlpatterns = [
    path("", views.index),
    path("health", views.health),
    path("api/state", views.state),
    path("api/orders", views.order_create),
    path("api/orders/<uuid:order_id>/action", views.order_action),
    path("api/orders/<uuid:order_id>/download", views.download),
    path("api/advance", views.advance),
    path("api/reset", views.reset),
    re_path(r"^assets/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}),
]
