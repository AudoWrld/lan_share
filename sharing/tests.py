import base64
import re
from unittest.mock import patch

from django.test import TestCase


class IndexViewTests(TestCase):
    @patch("sharing.views.get_local_ip", return_value="192.168.1.25")
    def test_index_displays_lan_url_and_qr_code(self, _get_local_ip):
        response = self.client.get("/")
        share_url = "http://192.168.1.25:80"

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, share_url)
        self.assertContains(response, "Scan to open LAN Share")

        match = re.search(rb'data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)', response.content)
        self.assertIsNotNone(match)
        svg = base64.b64decode(match.group(1))
        self.assertIn(b"<svg", svg)
        self.assertIn(b"<path", svg)
