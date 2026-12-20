"""Snapshot offline lesson assets (run with Python + lxml; no lesson HTML writes).

assets-map.json is a flat URL -> POSIX site-root-relative path object. Resolve
relative HTML URLs against BASE + '/lessons/' + slug, trim and strip fragments
(also for CSS URLs, which resolve against the stylesheet URL); keep queries.
Consumers may reattach a meaningful fragment after lookup. Data URLs stay
inline and do not enter the map. Unavailable/excluded targets are absent from
it; assets/asset-report.json records diagnostics and run counts.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import sys
import tempfile
from time import sleep
from urllib.error import HTTPError
from urllib.parse import unquote, urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml import html

from collect import B, BASE, HEAD, SLUGS

SITE = B.parent / 'site'
REPORT = SITE / 'assets' / 'asset-report.json'
MAP = B / 'assets-map.json'
MATH = 'https://cdn.jsdelivr.net/npm/mathjax@3.2.2/'
MATH_FILES = {MATH + 'es5/tex-svg-full.js': 'assets/mathjax/tex-svg-full.js',
              MATH + 'LICENSE': 'assets/mathjax/LICENSE'}
MAX_BYTES = 100_000_000
IMAGE = {'.gif', '.png', '.jpg', '.jpeg', '.webp', '.svg', '.avif', '.ico'}
MEDIA = IMAGE | {'.mp4', '.webm', '.ogv', '.woff2', '.woff', '.ttf', '.otf', '.eot'}
COVER = re.compile(r'https?://(?:www\.)?youtube\.com/embed/([\w-]{11})(?![\w-])')
THUMB = re.compile(r'/vi/([\w-]{11})/(maxresdefault|hqdefault)\.jpg')
CSS_STRING = r'''(?:"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')'''
CSS_COMMENT = r'/\*[\s\S]*?\*/'
CSS_URL = r'\burl\(\s*(?P<urlval>' + CSS_STRING + r'''|(?:\\[\s\S]|[^()"'\\])*?)\s*\)'''
CSS_TOKEN = re.compile(
    rf'(?P<comment>{CSS_COMMENT})|(?P<import>@import\b(?:{CSS_COMMENT}|{CSS_STRING}|[^;"\'])*;)' 
    rf'|(?P<url>{CSS_URL})|(?P<string>{CSS_STRING})', re.I)
CSS_IMPORT_VALUE = re.compile(r'@import\s*(?:' + CSS_URL + rf'|(?P<quoted>{CSS_STRING}))', re.I)
CSS_ESCAPE = re.compile(r'\\([0-9a-fA-F]{1,6})(?:\r\n|[\t\n\f\r ])?|\\(\r\n|[\s\S])')


def normalize(ref, base):
    return urldefrag(urljoin(base, ref.strip()))[0]


def suffix(url):
    return PurePosixPath(urlsplit(url).path).suffix.lower()


def srcset_candidates(text):
    # Split URL tokens on ASCII whitespace, not commas inside URL tokens.
    # A terminal comma ends a bare candidate. Descriptor commas only delimit
    # outside parentheses, matching the HTML srcset tokenization rules.
    ws = '\t\n\f\r '
    i = 0
    while i < len(text):
        while i < len(text) and text[i] in ws + ',':
            i += 1
        start = i
        while i < len(text) and text[i] not in ws:
            i += 1
        url = text[start:i]
        if not url:
            return
        yield url.rstrip(',')
        if url.endswith(','):
            continue
        depth = 0
        while i < len(text):
            c = text[i]
            i += 1
            if c == ',' and not depth:
                break
            if c == '(':
                depth += 1
            if c == ')' and depth:
                depth -= 1


def permitted(url):
    u = urlsplit(url)
    if u.scheme not in ('http', 'https') or u.username or u.password:
        return False
    if url in MATH_FILES:
        return True
    if u.hostname == 'img.youtube.com':
        return bool(THUMB.fullmatch(u.path))
    if u.hostname == 'www.3blue1brown.com':
        return u.path.startswith('/assets/') and suffix(url) in MEDIA | {'.css'}
    if u.hostname == 'storage.googleapis.com':
        return u.path.startswith('/3blue1brown-website-bucket/') and suffix(url) in MEDIA
    if u.hostname in ('fonts.googleapis.com', 'fonts.gstatic.com'):
        return (u.path in ('/css', '/css2') if u.hostname == 'fonts.googleapis.com'
                else suffix(url) in MEDIA)
    return False


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not permitted(newurl):
            raise ValueError(f'redirect to excluded URL: {newurl}')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def asset_path(url, kind):
    if url in MATH_FILES:
        return MATH_FILES[url]
    u = urlsplit(url)
    name = PurePosixPath(unquote(u.path)).name
    if (u.hostname == 'www.3blue1brown.com' and not u.query
            and re.fullmatch(r'[\w.-]+', name) and u.path == '/assets/' + name):
        return 'assets/' + name
    stem = re.sub(r'[^A-Za-z0-9_.-]+', '-', PurePosixPath(name).stem).strip('-.')[:70] or 'asset'
    ext = '.css' if kind == 'css' else suffix(url)
    subdir = 'css' if kind == 'css' else 'media'
    return f'assets/{subdir}/{stem}-{sha256(url.encode()).hexdigest()[:20]}{ext}'


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name + '.')
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_json(path, data):
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8'))


def fetch(url, kind):
    for attempt in range(3):
        try:
            headers = dict(HEAD, Accept='*/*', **{'Accept-Encoding': 'identity'})
            with build_opener(AssetRedirect()).open(Request(url, headers=headers), timeout=25) as response:
                mime = response.headers.get_content_type()
                data = response.read(MAX_BYTES + 1)
                length = response.headers.get('Content-Length')
                if not data or len(data) > MAX_BYTES or (length and int(length) != len(data)):
                    raise ValueError(f'invalid/incomplete payload: {len(data)} bytes; expected {length}')
                if mime == 'text/html' or data[:512].lstrip().lower().startswith((b'<!doctype html', b'<html')):
                    raise ValueError('received HTML instead of an asset')
                if kind == 'css' and mime not in ('text/css', 'text/plain', 'application/octet-stream'):
                    raise ValueError(f'not CSS: {mime}')
                if url == MATH + 'es5/tex-svg-full.js' and (mime not in ('application/javascript', 'text/javascript') or len(data) < 1_000_000):
                    raise ValueError('unexpected MathJax bundle type/size')
                if url == MATH + 'LICENSE' and b'Apache License' not in data:
                    raise ValueError('unexpected MathJax license text')
                return data
        except HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
        except ValueError:
            raise
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
        sleep(0.5 * (attempt + 1))


def decode_css_ref(token):
    if token.startswith(('"', "'")):
        token = token[1:-1]
    def unescape(m):
        if m[1]:
            n = int(m[1], 16)
            return chr(n) if 0 < n <= 0x10ffff and not 0xd800 <= n <= 0xdfff else '\ufffd'
        return '' if m[2] in ('\r\n', '\n', '\r', '\f') else m[2]
    return CSS_ESCAPE.sub(unescape, token)


class Collector:
    def __init__(self):
        self.refs = {}
        self.mapping = {}
        self.errors = []
        self.fallbacks = {}
        self.stats = Counter()
        self.css_stack = set()
        self.css_dropped = []
        self.math = Counter()
        self.math_env = Counter()

    def record_error(self, url, source, message):
        self.errors.append({'url': url, 'source': source, 'error': str(message)})
        print(f'ERROR {url} ({source}): {message}', file=sys.stderr, flush=True)

    def add(self, ref, base, kind):
        ref = ref.strip()
        if not ref or ref.startswith('#') or ref.lower().startswith('data:'):
            return
        url = normalize(ref, base)
        self.stats['references'] += 1
        if url not in self.refs:
            self.refs[url] = [kind, set()]
        self.refs[url][1].add(base)

    def scan(self):
        for slug in SLUGS:
            file = B / (slug + '.html')
            base = BASE + '/lessons/' + slug
            try:
                doc = html.fromstring(file.read_bytes(), parser=html.HTMLParser(encoding='utf-8'))
                main = doc.xpath('//main')[0]
            except (OSError, ValueError, IndexError) as exc:
                self.record_error(base, file.name, exc)
                continue
            for ref in doc.xpath('//link[contains(concat(" ",normalize-space(@rel)," ")," stylesheet ")]/@href'):
                self.add(ref, base, 'css')
            for ref in main.xpath('.//img/@src | .//video/@src | .//source/@src | .//@poster'):
                self.add(ref, base, 'media')
            for srcset in main.xpath('.//@srcset'):
                for ref in srcset_candidates(srcset):
                    self.stats['srcset_candidates'] += 1
                    self.add(ref, base, 'media')
            for node in doc.xpath('//script[@type="application/ld+json"]'):
                for video_id in COVER.findall(node.text or ''):
                    self.add(f'https://img.youtube.com/vi/{video_id}/maxresdefault.jpg', base, 'media')
            for node in main.xpath('.//code[contains(concat(" ",normalize-space(@class)," ")," language-math ")]'):
                self.stats['math_nodes'] += 1
                tex = node.text_content()
                self.math.update(re.findall(r'\\([a-zA-Z]+)', tex))
                self.math_env.update(re.findall(r'\\begin\{([^}]+)\}', tex))
        for url in MATH_FILES:
            self.add(url, MATH, 'vendor')

    def local_file(self, url, kind):
        path = asset_path(url, kind)
        output = SITE / path
        if not permitted(url):
            raise ValueError('excluded host/path/type (no embeds or tracking downloads)')
        if output.is_file() and output.stat().st_size > 0:
            return path, True
        atomic_write(output, fetch(url, kind))
        return path, False

    def css(self, url):
        if url in self.mapping:
            return self.mapping[url]
        if url in self.css_stack:
            self.css_dropped.append({'url': url, 'reason': 'CSS import cycle'})
            return None
        self.css_stack.add(url)
        path = asset_path(url, 'css')
        try:
            if not permitted(url):
                raise ValueError('excluded stylesheet host/path')
            # Cache original source separately so CSS can be re-localized if
            # its dependency cache is repaired. These files are not linked.
            cache = SITE / 'assets' / '.css-cache' / (sha256(url.encode()).hexdigest() + '.txt')
            cached = cache.is_file() and cache.stat().st_size > 0
            if not cached:
                atomic_write(cache, fetch(url, 'css'))
            source = cache.read_bytes().decode('utf-8-sig')

            def lookup(token, kind):
                ref = decode_css_ref(token)
                if not ref or ref.startswith('#') or ref.lower().startswith('data:'):
                    return ref
                absolute = normalize(ref, url)
                self.add(ref, url, kind)
                if kind == 'css':
                    dest = self.css(absolute)
                else:
                    dest = self.mapping.get(absolute)
                    if dest is None:
                        try:
                            dest, hit = self.local_file(absolute, kind)
                            self.mapping[absolute] = dest
                            self.stats['cache_hits' if hit else 'downloaded'] += 1
                        except Exception as exc:
                            self.record_error(absolute, url, exc)
                            return None
                if dest is None:
                    return None
                fragment = urldefrag(ref)[1]
                return posixpath.relpath(dest, posixpath.dirname(path)) + ('#' + fragment if fragment else '')

            def substitute(m):
                if m['comment'] is not None:
                    return '' if 'sourceMappingURL=' in m[0] else m[0]
                if m['import'] is not None:
                    im = CSS_IMPORT_VALUE.match(m[0])
                    dest = lookup(im['urlval'] or im['quoted'], 'css') if im else None
                    if dest and not dest.lower().startswith('data:'):
                        return '@import url(' + json.dumps(dest, ensure_ascii=False) + ')' + m[0][im.end():]
                    self.css_dropped.append({'url': url, 'rule': m[0], 'reason': 'unsupported/unavailable import'})
                    return ''
                if m['url'] is not None:
                    if decode_css_ref(m['urlval']).lower().startswith('data:'):
                        return m[0]
                    dest = lookup(m['urlval'], 'media')
                    # Replace unavailable URLs with inline, empty data instead
                    # of an empty URL (which could refer back to the document).
                    return 'url(' + json.dumps(dest or 'data:,', ensure_ascii=False) + ')'
                return m[0]

            data = CSS_TOKEN.sub(substitute, source).encode('utf-8')
            output = SITE / path
            if not output.is_file() or output.read_bytes() != data:
                atomic_write(output, data)
            self.mapping[url] = path
            self.stats['cache_hits' if cached else 'downloaded'] += 1
            return path
        except Exception as exc:
            self.record_error(url, ', '.join(sorted(self.refs[url][1])), exc)
            return None
        finally:
            self.css_stack.remove(url)

    def download(self, item):
        url, (kind, sources) = item
        try:
            path, cached = self.local_file(url, kind)
            return url, path, cached, None, None
        except Exception as exc:
            thumb = THUMB.fullmatch(urlsplit(url).path)
            if isinstance(exc, HTTPError) and exc.code == 404 and thumb and thumb[2] == 'maxresdefault':
                alt = f'https://img.youtube.com/vi/{thumb[1]}/hqdefault.jpg'
                try:
                    path, cached = self.local_file(alt, kind)
                    return url, path, cached, alt, f'maxresdefault: {exc}'
                except Exception as fallback:
                    exc = f'{exc}; fallback {alt}: {fallback}'
            return url, None, False, None, str(exc)

    def run(self, workers):
        self.scan()
        for url, (kind, _) in sorted(self.refs.items()):
            if kind == 'css':
                self.css(url)
        candidates = [(url, val) for url, val in sorted(self.refs.items())
                      if url not in self.mapping and val[0] != 'css']
        for error in self.errors:
            if error['url'] in self.refs:
                candidates = [item for item in candidates if item[0] != error['url']]
        print(f'Downloading/checking {len(candidates)} media and vendor URLs...', flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for url, path, cached, alt, note in pool.map(self.download, candidates):
                if path is None:
                    self.record_error(url, ', '.join(sorted(self.refs[url][1])), note)
                    continue
                self.mapping[url] = path
                self.stats['cache_hits' if cached else 'downloaded'] += 1
                if alt:
                    self.mapping[alt] = path
                    self.fallbacks[url] = {'url': alt, 'reason': note}
                    print(f'FALLBACK {url} -> {alt}: {note}', flush=True)
        files = set(self.mapping.values())
        self.stats.update({'unique_requested_urls': len(self.refs), 'mapped_urls': len(self.mapping),
                           'files': len(files), 'bytes': sum((SITE / p).stat().st_size for p in files),
                           'errors': len(self.errors), 'srcset_candidates': 0})
        by_extension = {}
        for path in sorted(files):
            row = by_extension.setdefault(PurePosixPath(path).suffix or '(none)', {'files': 0, 'bytes': 0})
            row['files'] += 1
            row['bytes'] += (SITE / path).stat().st_size
        report = {'stats': self.stats, 'by_extension': by_extension, 'errors': self.errors,
                  'thumbnail_fallbacks': self.fallbacks, 'css_dropped_rules': self.css_dropped,
                  'math_commands': self.math, 'math_environments': self.math_env}
        write_json(MAP, self.mapping)
        write_json(REPORT, report)
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.workers <= 16:
        parser.error('--workers must be in [1, 16]')
    Collector().run(args.workers)
