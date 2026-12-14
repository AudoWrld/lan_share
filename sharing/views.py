import base64
import json
import socket
import uuid
from io import BytesIO

import qrcode
from qrcode.image.svg import SvgPathImage
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from .models import Connection, Device, SharedFile


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def parse_uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None


def current_device(request):
    device_id = request.session.get("device_id")
    if not device_id:
        return None
    return Device.objects.filter(device_id=device_id).first()


def are_connected(a, b):
    return Connection.between(a, b).filter(status=Connection.ACCEPTED).exists()


def notify(device_id, payload):
    layer = get_channel_layer()
    async_to_sync(layer.group_send)(
        f"dev_{device_id}", {"type": "relay", "payload": payload}
    )


def file_json(f, me):
    return {
        "id": f.id,
        "name": f.filename,
        "size": f.file_size,
        "direction": "sent" if f.sender_id == me.id else "received",
        "uploaded_at": f.uploaded_at.isoformat(),
        "downloaded": f.downloaded_at is not None,
    }


def index(request):
    share_url = f"http://{get_local_ip()}:{request.get_port()}"
    qr = qrcode.QRCode(box_size=6, border=4)
    qr.add_data(share_url)
    qr.make(fit=True)
    image = qr.make_image(image_factory=SvgPathImage)
    buffer = BytesIO()
    image.save(buffer)
    qr_code = base64.b64encode(buffer.getvalue()).decode("ascii")
    return render(
        request,
        "sharing/index.html",
        {"share_url": share_url, "qr_code": f"data:image/svg+xml;base64,{qr_code}"},
    )


@csrf_exempt
@require_POST
def register_device(request):
    try:
        data = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    name = str(data.get("device_name") or "").strip()[:100]
    device = current_device(request)

    if device is None:
        device = Device()
        device.name = name or f"Device-{str(device.device_id)[:4]}"
        request.session["device_id"] = str(device.device_id)
    elif name:
        device.name = name

    device.ip_address = request.META.get("REMOTE_ADDR")
    device.last_seen = timezone.now()
    device.save()

    return JsonResponse(
        {
            "success": True,
            "device_id": str(device.device_id),
            "device_name": device.name,
            "ip_address": device.ip_address,
        }
    )


@csrf_exempt
@require_POST
def upload_file(request):
    me = current_device(request)
    if not me:
        return JsonResponse({"error": "Not registered"}, status=403)

    to = parse_uuid(request.POST.get("to"))
    uploaded = request.FILES.get("file")
    if not to or not uploaded:
        return JsonResponse({"error": "Missing recipient or file"}, status=400)

    receiver = Device.objects.filter(device_id=to).first()
    if not receiver or not are_connected(me, receiver):
        return JsonResponse({"error": "Not connected to this device"}, status=403)

    shared = SharedFile.objects.create(
        sender=me,
        receiver=receiver,
        file=uploaded,
        filename=uploaded.name,
        file_size=uploaded.size,
    )

    notify(
        receiver.device_id,
        {
            "type": "file_offer",
            "id": shared.id,
            "name": shared.filename,
            "size": shared.file_size,
            "from": str(me.device_id),
            "from_name": me.name,
        },
    )

    return JsonResponse({"success": True, "file": file_json(shared, me)})


def list_files(request, peer_id):
    me = current_device(request)
    if not me:
        return JsonResponse({"error": "Not registered"}, status=403)

    peer = Device.objects.filter(device_id=peer_id).first()
    if not peer or not are_connected(me, peer):
        return JsonResponse({"error": "Not connected to this device"}, status=403)

    files = SharedFile.objects.filter(
        Q(sender=me, receiver=peer) | Q(sender=peer, receiver=me)
    )
    return JsonResponse({"files": [file_json(f, me) for f in files]})


def download_file(request, file_id):
    me = current_device(request)
    if not me:
        return JsonResponse({"error": "Not registered"}, status=403)

    shared = SharedFile.objects.filter(id=file_id).first()
    if not shared or me.id not in (shared.sender_id, shared.receiver_id):
        return JsonResponse({"error": "Not authorized"}, status=403)

    if shared.receiver_id == me.id and shared.downloaded_at is None:
        SharedFile.objects.filter(pk=shared.pk).update(downloaded_at=timezone.now())

    return FileResponse(
        shared.file.open("rb"), as_attachment=True, filename=shared.filename
    )


@csrf_exempt
@require_http_methods(["DELETE", "POST"])
def delete_file(request, file_id):
    me = current_device(request)
    if not me:
        return JsonResponse({"error": "Not registered"}, status=403)

    shared = (
        SharedFile.objects.select_related("receiver")
        .filter(id=file_id, sender=me)
        .first()
    )
    if not shared:
        return JsonResponse({"error": "File not found"}, status=404)

    receiver_id = shared.receiver.device_id
    shared.file.delete(save=False)
    shared.delete()

    notify(
        receiver_id,
        {"type": "file_removed", "id": file_id, "from": str(me.device_id)},
    )

    return JsonResponse({"success": True})
