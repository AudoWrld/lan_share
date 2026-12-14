from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/register/", views.register_device, name="register"),
    path("api/upload/", views.upload_file, name="upload"),
    path("api/files/<uuid:peer_id>/", views.list_files, name="files"),
    path("api/download/<int:file_id>/", views.download_file, name="download"),
    path("api/delete/<int:file_id>/", views.delete_file, name="delete"),
]
