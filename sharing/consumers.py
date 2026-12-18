import hashlib
import hmac
import time
import uuid
from collections import defaultdict

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import Connection, Device

ONLINE = defaultdict(int)
RECENT = defaultdict(list)

KINDS = {"connect_request", "connect_response", "disconnect_peer", "rename", "ping"}

REQUEST_LIMIT = 10
REQUEST_WINDOW = 60


def pair_code(connection_id):
    digest = hmac.new(
        settings.SECRET_KEY.encode(), str(connection_id).encode(), hashlib.sha256
    ).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 10000:04d}"


def allow_request(device_id):
    now = time.monotonic()
    window = [t for t in RECENT[device_id] if now - t < REQUEST_WINDOW]
    if len(window) >= REQUEST_LIMIT:
        RECENT[device_id] = window
        return False
    window.append(now)
    RECENT[device_id] = window
    return True


def valid_uuid(value):
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


class LanConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.device = await self.load_device()
        if not self.device:
            self.device_id = None
            await self.close(code=4401)
            return
        self.device_id = str(self.device.device_id)
        self.group = f"dev_{self.device_id}"
        await self.channel_layer.group_add("lobby", self.channel_name)
        await self.channel_layer.group_add(self.group, self.channel_name)
        ONLINE[self.device_id] += 1
        await self.accept()
        await self.send_json(
            {"type": "hello", "id": self.device_id, "name": self.device.name}
        )
        await self.set_active(True)
        await self.channel_layer.group_send("lobby", {"type": "refresh"})
        for item in await self.pending_incoming():
            await self.send_json({"type": "connect_request", **item})

    async def disconnect(self, code):
        if not getattr(self, "device_id", None):
            return
        await self.channel_layer.group_discard("lobby", self.channel_name)
        await self.channel_layer.group_discard(self.group, self.channel_name)
        ONLINE[self.device_id] -= 1
        if ONLINE[self.device_id] <= 0:
            ONLINE.pop(self.device_id, None)
            RECENT.pop(self.device_id, None)
            await self.set_active(False)
        await self.channel_layer.group_send("lobby", {"type": "refresh"})

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        kind = content.get("type")
        if kind in KINDS:
            await getattr(self, f"on_{kind}")(content)

    async def on_ping(self, content):
        await self.send_json({"type": "pong"})

    async def on_connect_request(self, content):
        to = content.get("to")
        if not to or to == self.device_id or to not in ONLINE:
            return
        if not allow_request(self.device_id):
            await self.send_json(
                {"type": "notice", "message": "Too many requests, try again shortly"}
            )
            return
        connection_id = await self.create_request(to)
        if connection_id is None:
            await self.send_json(
                {
                    "type": "notice",
                    "message": "Already connected or a request is pending",
                }
            )
            return
        await self.relay_to(
            to,
            {
                "type": "connect_request",
                "connection": connection_id,
                "from": self.device_id,
                "name": self.device.name,
                "code": pair_code(connection_id),
            },
        )
        await self.refresh_pair(to)

    async def on_connect_response(self, content):
        accept = bool(content.get("accept"))
        result = await self.respond(content.get("connection"), accept)
        if not result:
            return
        peer_id, peer_name = result
        await self.relay_to(
            peer_id,
            {
                "type": "connect_result",
                "accepted": accept,
                "peer": self.device_id,
                "name": self.device.name,
                "mine": False,
            },
        )
        await self.send_json(
            {
                "type": "connect_result",
                "accepted": accept,
                "peer": peer_id,
                "name": peer_name,
                "mine": True,
            }
        )
        await self.refresh_pair(peer_id)

    async def on_disconnect_peer(self, content):
        to = content.get("to")
        if not to or not valid_uuid(to):
            return
        closed = await self.close_connection(to)
        if not closed:
            return
        await self.relay_to(
            to,
            {
                "type": "connection_closed",
                "peer": self.device_id,
                "name": self.device.name,
            },
        )
        await self.send_json({"type": "connection_closed", "peer": to, "name": ""})
        await self.refresh_pair(to)

    async def on_rename(self, content):
        name = str(content.get("name", "")).strip()[:100]
        if not name:
            return
        self.device.name = name
        await self.save_name(name)
        await self.send_json({"type": "hello", "id": self.device_id, "name": name})
        await self.channel_layer.group_send("lobby", {"type": "refresh"})

    async def relay(self, event):
        await self.send_json(event["payload"])

    async def refresh(self, event):
        await self.send_json({"type": "peers", "peers": await self.build_peers()})

    async def relay_to(self, device_id, payload):
        await self.channel_layer.group_send(
            f"dev_{device_id}", {"type": "relay", "payload": payload}
        )

    async def refresh_pair(self, other_id):
        await self.channel_layer.group_send(f"dev_{other_id}", {"type": "refresh"})
        await self.channel_layer.group_send(self.group, {"type": "refresh"})

    @database_sync_to_async
    def load_device(self):
        session = self.scope.get("session")
        if session is None:
            return None
        device_id = session.get("device_id")
        if not device_id:
            return None
        return Device.objects.filter(device_id=device_id).first()

    @database_sync_to_async
    def set_active(self, active):
        Device.objects.filter(pk=self.device.pk).update(
            is_active=active, last_seen=timezone.now()
        )
        if not active:
            Connection.objects.filter(
                from_device=self.device, status=Connection.PENDING
            ).update(status=Connection.CLOSED)

    @database_sync_to_async
    def save_name(self, name):
        Device.objects.filter(pk=self.device.pk).update(name=name)

    @database_sync_to_async
    def create_request(self, to):
        if not valid_uuid(to):
            return None
        other = Device.objects.filter(device_id=to).first()
        if not other:
            return None
        live = Connection.between(self.device, other).filter(
            status__in=[Connection.PENDING, Connection.ACCEPTED]
        )
        if live.exists():
            return None
        connection = Connection.objects.create(from_device=self.device, to_device=other)
        return connection.id

    @database_sync_to_async
    def respond(self, connection_id, accept):
        try:
            connection_id = int(connection_id)
        except (TypeError, ValueError):
            return None
        connection = (
            Connection.objects.select_related("from_device")
            .filter(id=connection_id, to_device=self.device, status=Connection.PENDING)
            .first()
        )
        if not connection:
            return None
        connection.status = Connection.ACCEPTED if accept else Connection.REJECTED
        connection.save()
        return str(connection.from_device.device_id), connection.from_device.name

    @database_sync_to_async
    def close_connection(self, to):
        other = Device.objects.filter(device_id=to).first()
        if not other:
            return 0
        return (
            Connection.between(self.device, other)
            .filter(status__in=[Connection.PENDING, Connection.ACCEPTED])
            .update(status=Connection.CLOSED)
        )

    @database_sync_to_async
    def pending_incoming(self):
        pending = Connection.objects.select_related("from_device").filter(
            to_device=self.device, status=Connection.PENDING
        )
        return [
            {
                "connection": c.id,
                "from": str(c.from_device.device_id),
                "name": c.from_device.name,
                "code": pair_code(c.id),
            }
            for c in pending
        ]

    @database_sync_to_async
    def build_peers(self):
        ids = [i for i in ONLINE if i != self.device_id]
        devices = Device.objects.filter(device_id__in=ids).order_by("name")
        connections = Connection.objects.filter(
            Q(from_device=self.device) | Q(to_device=self.device),
            status__in=[Connection.PENDING, Connection.ACCEPTED],
        )
        states = {}
        for c in connections:
            if c.from_device_id == self.device.id:
                other = c.to_device_id
                state = (
                    "connected" if c.status == Connection.ACCEPTED else "pending_out"
                )
            else:
                other = c.from_device_id
                state = "connected" if c.status == Connection.ACCEPTED else "pending_in"
            states[other] = (state, c.id)
        peers = []
        for d in devices:
            state, connection_id = states.get(d.id, ("none", None))
            code = pair_code(connection_id) if state.startswith("pending") else None
            peers.append(
                {
                    "id": str(d.device_id),
                    "name": d.name,
                    "ip": d.ip_address,
                    "status": state,
                    "connection": connection_id,
                    "code": code,
                }
            )
        return peers
