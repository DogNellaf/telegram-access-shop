from django.conf import settings
from django.urls import path, re_path
from django.views.static import serve

from . import miniapp, views

urlpatterns = [
    path("miniapp/", miniapp.index),
    path("miniapp/api/state", miniapp.state),
    path("miniapp/api/orders", miniapp.create_order),
    path("miniapp/api/orders/<uuid:order_id>/checkout", miniapp.checkout),
    path("miniapp/api/orders/<uuid:order_id>/cancel", miniapp.cancel),
    path("miniapp/api/orders/<uuid:order_id>/deliver", miniapp.deliver),
    path("miniapp/api/orders/<uuid:order_id>/lessons/<int:lesson_index>", miniapp.lesson),
    path("miniapp/api/orders/<uuid:order_id>/lessons/<int:lesson_index>/captions", miniapp.lesson, {"captions": True}),
    path("", views.index),
    path("health", views.health),
    path("api/state", views.state),
    path("api/orders", views.order_create),
    path("api/orders/<uuid:order_id>/action", views.order_action),
    path("api/orders/<uuid:order_id>/download", views.download),
    path("api/orders/<uuid:order_id>/lessons/<int:lesson_index>", views.lesson),
    path("api/orders/<uuid:order_id>/lessons/<int:lesson_index>/captions", views.lesson, {"captions": True}),
    path("api/advance", views.advance),
    path("api/reset", views.reset),
    re_path(r"^assets/(?P<path>.*)$", serve, {"document_root": settings.STATIC_ROOT}),
]
