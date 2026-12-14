from django.urls import path

from .consumers import LanConsumer

websocket_urlpatterns = [
    path("ws/lan/", LanConsumer.as_asgi()),
]
