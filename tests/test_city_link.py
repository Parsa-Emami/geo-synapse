# SPDX-License-Identifier: MIT
"""The research dashboard shares neither the selected station nor its study data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class CityLink(TestCase):
    def test_local_build_has_priority_and_partial_build_is_never_mounted(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'dist'
            folder.mkdir()
            (folder / 'index.html').write_text('Atlas', encoding='utf-8')
            config = Settings(data_dir=Path(tmp) / 'runtime', ai_backend='disabled')
            with patch('app.main.ATLAS', folder):
                with TestClient(create_app(config)) as client:
                    self.assertEqual(client.get('/atlas/').status_code, 404)
                    self.assertIn('href="https://parsa-emami.github.io/geo-synapse/#tehran"', client.get('/').text)
                (folder / 'tehran').mkdir()
                (folder / 'tehran/index.json').write_text('{}', encoding='utf-8')
                with TestClient(create_app(config)) as client:
                    self.assertIn('href="/atlas/#tehran"', client.get('/').text)
                    self.assertEqual(client.get('/atlas/').text, 'Atlas')
                    self.assertEqual(client.get('/atlas/tehran/index.json').json(), {})
