"""Run from the website repository root. No secrets or third-party modules needed."""
import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

FEED = 'https://taxifare.org/changes/feed.xml'
DIRECTORY = Path('docs/journeypin/data')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, low=0, high=1_000_000):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'Duplicate JSON field: {key}')
        result[key] = value
    return result


def publish(folder, version):
    data = (folder / 'taxi-fares.json').read_bytes()
    require(len(data) <= 512 * 1024, 'Fare file exceeds 512 KiB')
    rows = json.loads(data, object_pairs_hook=unique_fields)
    require(isinstance(rows, list) and 1 <= len(rows) <= 500, 'Expected 1–500 regions')
    names = set()
    for r in rows:
        require(isinstance(r, dict), 'Expected a region object')
        city = r['city']
        allowed = {'city', 'source', 'currency', 'bounds', 'base', 'included', 'tiers',
                   'partyIncrement', 'minimum', 'continuous', 'temporaryFrom',
                   'temporaryUntil', 'temporaryExtra'}
        require(r.keys() <= allowed and isinstance(r['bounds'], list)
                and isinstance(r['tiers'], list), city)
        require(0 < len(city) <= 100 and city.strip() == city and city.casefold() not in names, city)
        names.add(city.casefold())
        require(not any(c.isspace() for c in r['source']), city)
        source = urlsplit(r['source'])
        require(source.scheme == 'https' and source.hostname and source.username is None, city)
        require(re.fullmatch('[A-Z]{3}', r['currency']), city)
        south, north, west, east = r['bounds']
        require(all(number(v, -180, 180) for v in r['bounds']) and -90 <= south < north <= 90 and west < east, city)
        require(number(r['base']) and number(r['included'], 0, 150000), city)
        require(number(r.get('partyIncrement', 0)) and number(r.get('minimum', 0)), city)
        require(type(r.get('continuous', False)) is bool, city)
        if any(k.startswith('temporary') for k in r):
            require(date.fromisoformat(r['temporaryFrom']) <= date.fromisoformat(r['temporaryUntil'])
                    and number(r['temporaryExtra']), city)
        previous = r['included']
        require(1 <= len(r['tiers']) <= 20, city)
        for i, tier in enumerate(r['tiers']):
            require(isinstance(tier, dict) and tier.keys() <= {'meters', 'price', 'until'}, city)
            require(number(tier['meters'], 1, 150000) and number(tier['price']) and tier['price'] > 0, city)
            if i + 1 < len(r['tiers']):
                require(number(tier['until']) and previous < tier['until'] < 150000, city)
                previous = tier['until']
            else:
                require('until' not in tier, city)
    manifest = folder / 'manifest.json'
    old = json.loads(manifest.read_bytes(), object_pairs_hook=unique_fields)
    require(old['schemaVersion'] == 1 and old['file'] == 'taxi-fares.json'
            and type(old['fareVersion']) is int and isinstance(old['regions'], list)
            and old['regions'], 'Invalid previous manifest')
    require(old['fareVersion'] < version <= 2**53 - 1, 'Increase fareVersion')
    require(set(old['regions']).issubset(names), 'Missing previously supported region')
    new = dict(schemaVersion=1, fareVersion=version, file='taxi-fares.json',
               updatedAt=datetime.now(timezone.utc).date().isoformat(),
               sha256=hashlib.sha256(data).hexdigest(), regions=sorted(names))
    output = json.dumps(new, ensure_ascii=False, indent=2) + '\n'
    require(len(output.encode()) <= 4096, 'Manifest exceeds 4 KiB')
    manifest.write_text(output, encoding='utf-8')
    print(f'Created {manifest} for {len(names)} regions, revision {version}')


def changes(raw, cache):
    require(len(raw) <= 2_000_000 and b'<!DOCTYPE' not in raw.upper(), 'Invalid feed size or DTD')
    root = ET.fromstring(raw)
    for element in root.iter():
        element.tag = element.tag.rsplit('}', 1)[-1]
    if root.tag == 'rss':
        require(len(root.findall('channel')) == 1, 'Expected one RSS channel')
        entries = root.findall('channel/item')
    else:
        require(root.tag == 'feed', 'Expected RSS or Atom')
        entries = root.findall('entry')
    require(0 < len(entries) <= 5000, 'Empty or unexpected feed')
    previous = set(json.loads(cache.read_bytes())) if cache.exists() else set()
    current = {}
    for entry in entries:
        title = (entry.findtext('title') or '').strip()
        require(bool(title), 'Feed entry missing title')
        fields = [(k, ''.join(entry.find(k).itertext())) for k in
                  ('guid', 'id', 'title', 'pubDate', 'updated', 'description', 'summary', 'content')
                  if entry.find(k) is not None]
        fields.extend(('link', link.get('href') or link.text) for link in entry.findall('link'))
        digest = hashlib.sha256(json.dumps(fields).encode()).hexdigest()
        current[digest] = re.sub(r'[^\w .,/–-]', ' ', title)[:140]
    cache.write_text(json.dumps(list(current)), encoding='utf-8')
    new = [title for key, title in current.items() if key not in previous]
    return new if previous else None


def check(cache):
    req = Request(FEED, headers={'User-Agent': 'JourneyPin fare updates/1.0 (support@woosyume.dev)'})
    with urlopen(req, timeout=20) as response:
        require(urlsplit(response.url).scheme == 'https', 'Unexpected redirect')
        require(response.status == 200, 'Unexpected feed status')
        raw = response.read(2_000_001)
    new = changes(raw, cache)
    if new is None:
        text = 'Saved the first feed snapshot.'
    else:
        text = f'{len(new)} new or revised items.'
        if new:
            print(f'::notice::{len(new)} taxi tariff updates to review')
            text += '\n\n' + '\n'.join('- ' + title for title in new)
    print(text)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as file:
            file.write('## JourneyPin fare review\n\n' + text +
                       '\n\n[Review source changes](https://taxifare.org/changes/). No fares were published.\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    update = commands.add_parser('publish')
    update.add_argument('version', type=int)
    update.add_argument('--directory', type=Path, default=DIRECTORY)
    monitor = commands.add_parser('check')
    monitor.add_argument('--cache', type=Path, default=Path('journeypin-feed-state.json'))
    args = parser.parse_args()
    if args.command == 'publish':
        publish(args.directory, args.version)
    else:
        check(args.cache)
