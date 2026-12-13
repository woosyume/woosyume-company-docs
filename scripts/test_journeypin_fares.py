import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError
from xml.etree.ElementTree import ParseError

import journeypin_fares as fares


def feed(*titles):
    items = ''.join(f'<item><guid>{i}</guid><title>{t}</title></item>'
                    for i, t in enumerate(titles))
    return f'<rss><channel>{items}</channel></rss>'.encode()


class FareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'data'
        shutil.copytree(fares.DIRECTORY, self.folder)
        self.manifest = self.folder / 'manifest.json'
        self.data = self.folder / 'taxi-fares.json'
        self.old = json.loads(self.manifest.read_bytes())
        self.rows = json.loads(self.data.read_bytes())

    def test_release(self):
        self.assertEqual(self.old['regions'], sorted(r['city'].casefold() for r in self.rows))
        self.assertEqual(self.old['sha256'], hashlib.sha256(self.data.read_bytes()).hexdigest())
        self.data.write_bytes(self.data.read_bytes() + b'\n')
        version = self.old['fareVersion'] + 1
        fares.publish(self.folder, version)
        new = json.loads(self.manifest.read_bytes())
        self.assertEqual(new['fareVersion'], version)
        self.assertEqual(new['sha256'], hashlib.sha256(self.data.read_bytes()).hexdigest())

    def test_rejected_release(self):
        original = self.manifest.read_bytes()
        v = self.old['fareVersion']
        for rows, version in [(self.rows, v), (self.rows[1:], v+1),
                              (self.rows + self.rows[:1], v+1)] + [
                ([dict(self.rows[0], **change)] + self.rows[1:], v+1)
                for change in (dict(currency='usd'), dict(base=True), dict(tiers=[]),
                               dict(minimun=1), dict(bounds=[1, 0, 2, 3]))]:
            self.data.write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                fares.publish(self.folder, version)
            self.assertEqual(original, self.manifest.read_bytes())
        self.manifest.unlink()
        self.data.write_text(json.dumps(self.rows))
        with self.assertRaises(FileNotFoundError):
            fares.publish(self.folder, v+1)

    @patch('journeypin_fares.urlopen')
    def test_review(self, fetch):
        cache = self.folder / 'cache'
        summary = self.folder / 'summary'
        response = fetch.return_value.__enter__.return_value
        response.url, response.status = fares.FEED, 200
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)):
            response.read.return_value = feed('Tokyo', 'Paris')
            fares.check(cache)
            self.assertIn('first feed snapshot', summary.read_text())
            original = cache.read_bytes()
            for raw in (b'<rss>', b'<html><item><title>X</title></item></html>',
                        feed(), feed('Osaka', ''), b'<!DOCTYPE rss>' + feed('X')):
                response.read.return_value = raw
                with self.assertRaises((ValueError, ParseError)):
                    fares.check(cache)
                self.assertEqual(original, cache.read_bytes())
            fetch.side_effect = URLError('offline')
            with self.assertRaises(URLError):
                fares.check(cache)
            self.assertEqual(original, cache.read_bytes())
            fetch.side_effect = None
            response.read.return_value = feed('Tokyo revised', 'Paris', 'Osaka')
            fares.check(cache)
            self.assertIn('- Tokyo revised\n- Osaka', summary.read_text())
            self.assertNotIn('Paris', summary.read_text())
            fares.check(cache)
            self.assertIn('0 new or revised', summary.read_text())
