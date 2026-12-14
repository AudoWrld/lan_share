import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone


class Device(models.Model):
    device_id = models.UUIDField(default=uuid.uuid4, unique=True)
    name = models.CharField(max_length=100)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    is_active = models.BooleanField(default=False)
    last_seen = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.ip_address})"

    class Meta:
        ordering = ["name"]


class Connection(models.Model):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CLOSED = "closed"

    STATUS_CHOICES = [
        (PENDING, "Pending"),
        (ACCEPTED, "Accepted"),
        (REJECTED, "Rejected"),
        (CLOSED, "Closed"),
    ]

    from_device = models.ForeignKey(
        Device, on_delete=models.CASCADE, related_name="outgoing_connections"
    )
    to_device = models.ForeignKey(
        Device, on_delete=models.CASCADE, related_name="incoming_connections"
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def between(cls, a, b):
        return cls.objects.filter(
            Q(from_device=a, to_device=b) | Q(from_device=b, to_device=a)
        )

    def __str__(self):
        return f"{self.from_device} -> {self.to_device} [{self.status}]"


class SharedFile(models.Model):
    sender = models.ForeignKey(
        Device, on_delete=models.CASCADE, related_name="sent_files"
    )
    receiver = models.ForeignKey(
        Device, on_delete=models.CASCADE, related_name="received_files"
    )
    file = models.FileField(upload_to="shared_files/")
    filename = models.CharField(max_length=255)
    file_size = models.BigIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)
    downloaded_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.filename

    class Meta:
        ordering = ["-uploaded_at"]
