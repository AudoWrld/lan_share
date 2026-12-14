# LAN File Share

A small Django web app for discovering devices on a local network and sharing
files between them. Open the app on each device, connect after the other device
accepts the request, then send files through the browser.

## Features

- Shows devices that are currently connected to the app.
- Lets devices request and accept file-sharing connections.
- Shares files through the app and stores them locally.
- Provides a copyable LAN link and a QR code to open the page on another device.
- Includes a WebSocket-powered live connection status and device list.

## Requirements

- Python compatible with the Django version installed from `requirements.txt`
- Devices must be able to reach the computer running the app on the local network

## Setup

From the project directory, create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies and initialize the SQLite database:

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
```

## Run

Listen on all network interfaces so other devices on the LAN can connect:

```powershell
python manage.py runserver 0.0.0.0:8000
```

Open `http://127.0.0.1:8000/` on the host computer. On another device connected
to the same network, scan the QR code shown on the page or open the LAN address
shown beside it. If needed, find the host computer's local IPv4 address with
`ipconfig`. Allow incoming connections to port `8000` in the host firewall if
devices cannot connect.

## Sharing files

1. Open the app on both devices.
2. Select **Connect** for the other device.
3. Accept the connection request on that device.
4. Choose files or drag them into the sharing area.

Files are stored under `media/shared_files/`. The default database is
`db.sqlite3`.

## Tests

Run the app tests with:

```powershell
python manage.py test sharing
```

## Network and deployment notes

The default settings are intended for local development and a trusted LAN, not
for public deployment. In particular, debug mode is enabled, all hosts are
allowed, and the secret key is development-only. Do not expose this server to
the public internet without configuring appropriate production security.

Device presence and Channels messages use in-memory state by default, so run a
single app server process for the LAN-sharing workflow.
