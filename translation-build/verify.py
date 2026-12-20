"""Offline structural and headless-render verification for the built site."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lxml import html

from collect import B, SLUGS

S = B.parent / 'site'
expected = json.loads((S / 'verification.json').read_text('utf-8'))
Q = json.loads((B / 'quizzes.json').read_text('utf-8'))
EDGE = Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
FORBIDDEN = ['您', '偏差', '坡度', '包裹', '你好世界', '代币', '非嵌入矩阵', '取消嵌入矩阵', '解嵌入矩阵', '重量']
QUIZ_XPATH = './/*[contains(@class,"local-quiz") and not(contains(@class,"local-quiz-"))]'
FREE_XPATH = './/*[contains(@class,"local-free") and not(contains(@class,"local-free-"))]'


def classes(el):
    return (el.get('class') or '').split()


def verify(s):
    p = S / (s + '.html')
    d = html.fromstring(p.read_bytes(), parser=html.HTMLParser(encoding='utf-8'))
    errors = []

    def check(cond, msg):
        if not cond:
            errors.append(msg)

    check(d.get('lang') == 'zh-CN', 'language')
    check(d.get('data-lang') == 'zh', 'default data-lang')
    check(len(d.xpath('//h1')) == 1, 'h1 count')
    for value in d.xpath('//@src|//@poster|//link[@rel="stylesheet"]/@href|//script[@src]/@src'):
        u = urlsplit(value)
        if u.scheme != 'data':
            check(
                not u.scheme and not u.netloc and (S / unquote(u.path)).is_file(),
                'asset ' + value,
            )
    for value in d.xpath('//a/@href'):
        u = urlsplit(value)
        if not u.scheme and not u.netloc and not u.path.startswith('/'):
            t = S / unquote(u.path) if u.path else p
            check(t.is_file(), 'route ' + value)
            if u.fragment and t.is_file():
                td = (
                    html.fromstring(t.read_bytes(), parser=html.HTMLParser(encoding='utf-8'))
                    if t != p
                    else d
                )
                check(
                    bool(td.xpath('//*[@id=$id]', id=unquote(u.fragment))),
                    'anchor ' + value,
                )
    ids = [e.get('id') for e in d.iter() if isinstance(e.tag, str) and e.get('id')]
    check(len(ids) == len(set(ids)), 'duplicate ids: ' + str([x for x in set(ids) if ids.count(x) > 1][:5]))

    if s != 'index':
        i = SLUGS.index(s)
        refs = d.xpath('//main/section[contains(@class,"grid-cols-3")]/a/@href')
        check(refs == [SLUGS[j] + '.html' for j in (i - 1, i + 1) if 0 <= j < len(SLUGS)], 'previous/next order ' + str(refs))
        check(len(d.xpath('//main//video')) == expected[s]['animations'], 'video count')
        main = d.xpath('//main')[0]

        # Language switch and bilingual structure.
        langs = d.xpath('//header//*[@data-set-lang]/@data-set-lang')
        check(langs == ['zh', 'en', 'both'], 'language switch ' + str(langs))
        h1 = d.xpath('//h1')[0]
        check(main.xpath('.//h1') == [h1], 'h1 in main')
        check(bool(h1.xpath('./span[contains(@class,"local-zh")]')), 'h1 zh title')
        check(bool(h1.xpath('./span[contains(@class,"local-en")]')), 'h1 en title')
        check(h1.xpath('./span[contains(@class,"local-zh")]/text()')[0] == expected[s]['title'], 'h1 zh text')
        check(h1.xpath('./span[contains(@class,"local-en")]/text()')[0] == expected[s]['title_en'], 'h1 en text')
        zh_count = len(main.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " local-zh ")]'))
        en_count = len(main.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " local-en ")]'))
        check(zh_count > 0 and en_count > 0, 'bilingual spans')
        check(zh_count == expected[s].get('zh_blocks') and en_count == expected[s].get('en_blocks'), 'bilingual span counts')

        # Quizzes and free-response widgets.
        items = Q.get('questions', {}).get(s, [])
        quizzes = main.xpath(QUIZ_XPATH)
        check(len(quizzes) == len(items) == expected[s].get('quizzes'), 'quiz count')
        check(not main.xpath('.//form'), 'leftover form')
        for idx, (widget, item) in enumerate(zip(quizzes, items)):
            qid = f'{s}-q{idx + 1}'
            check(widget.get('data-quiz-id') == qid, 'quiz id ' + qid)
            check(widget.get('data-answer') == str(item['answer']), 'quiz answer ' + qid)
            options = widget.xpath('.//label[contains(@class,"local-quiz-option")]')
            check(len(options) == len(item['zh']['choices']) == len(item['en']['choices']), 'quiz options ' + qid)
            check(len(widget.xpath('.//input[@type="radio"]')) == len(options), 'quiz radios ' + qid)
            for label in options:
                check(bool(label.xpath('.//span[contains(@class,"local-zh")]')), 'option zh ' + qid)
                check(bool(label.xpath('.//span[contains(@class,"local-en")]')), 'option en ' + qid)
            check(bool(widget.xpath('.//button[@data-action="check"]')), 'quiz action ' + qid)
            check(bool(widget.xpath('.//div[contains(@class,"local-quiz-explanation")]')), 'quiz explanation ' + qid)
        free_items = Q.get('free', {})
        free_expected = 1 if s in free_items else 0
        frees = main.xpath(FREE_XPATH)
        check(len(frees) == free_expected == expected[s].get('free'), 'free widget count')
        check(len(main.xpath('.//textarea')) == free_expected, 'textarea count')
        for widget in frees:
            check(bool(widget.xpath('.//textarea[contains(@class,"local-free-input")]')), 'free textarea')
            check(widget.get('data-delay') == '5000', 'free delay')
            check(bool(widget.xpath('.//button[@data-action="reveal"][@disabled]')), 'free reveal delayed')
            check(bool(widget.xpath('.//div[contains(@class,"local-free-answer")][@hidden]')), 'free answer hidden')

        # No original page buttons should remain outside local widgets.
        stray_buttons = [
            b for b in main.xpath('.//button')
            if not b.xpath('ancestor::*[contains(@class,"local-quiz") or contains(@class,"local-free")]')
        ]
        check(not stray_buttons, 'stray buttons ' + str(len(stray_buttons)))

        # Translation polish checks on visible text and text attributes.
        for el in main.iter():
            if not isinstance(el.tag, str):
                continue
            texts = [el.text or ''] + [c.tail or '' for c in el]
            for attr in ('placeholder', 'title', 'aria-label', 'alt'):
                texts.append(el.get(attr) or '')
            for txt in texts:
                for term in FORBIDDEN:
                    if term in txt:
                        errors.append('forbidden term ' + term + ': ' + txt[:60])
    else:
        check(d.xpath('//main//ol/li/a/@href') == [i + '.html' for i in SLUGS], 'catalog order')
        check(bool(d.xpath('//main//h1//span[contains(@class,"local-zh")]')), 'index zh title')
        check(bool(d.xpath('//main//h1//span[contains(@class,"local-en")]')), 'index en title')

    with tempfile.TemporaryDirectory(prefix='3b1b-edge-qa-', ignore_cleanup_errors=True) as f:
        args = [
            str(EDGE),
            '--headless=new',
            '--disable-gpu',
            '--no-first-run',
            '--no-proxy-server',
            '--disable-background-networking',
            '--host-resolver-rules=MAP * ~NOTFOUND',
            '--user-data-dir=' + f,
            '--virtual-time-budget=6500',
            '--dump-dom',
            p.as_uri(),
        ]
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=25)
        dom = r.stdout.decode('utf-8', 'replace')
        n = dom.count('<mjx-container')
        check(r.returncode == 0 and '<h1' in dom, 'browser load')
        check('data-lang="zh"' in dom, 'browser language init')
        check(n == expected.get(s, {}).get('formulas', 0), 'rendered formula count ' + str(n))
        check('data-mjx-error' not in dom, 'TeX render error')
    print(s, 'formulas', n, 'PASS' if not errors else '; '.join(errors[:8]), flush=True)
    return errors


if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=3) as p:
        failures = list(p.map(verify, ['index', *SLUGS]))
    if any(failures):
        sys.exit(1)
