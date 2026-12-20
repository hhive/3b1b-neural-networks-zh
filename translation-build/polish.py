"""Terminology and wording polish for the translated lesson pages.

Reads translation-build/translated/*.html, applies deterministic wording fixes
and Chinese glosses for retained English example sentences, verifies each page
against the raw download, and writes the result back atomically.

Usage: python polish.py [--check]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from lxml import html

from localize import TITLES, verify, main_match, parse
from collect import B, SLUGS

OUT = B / 'translated'
HARD = {'script', 'style', 'svg', 'code', 'pre', 'math', 'kbd', 'samp', 'mjx-container'}
ATTRS = ('placeholder', 'title', 'aria-label', 'alt')

# Ordered substring replacements applied to visible text nodes and text attrs.
RULES = [
    ('您', '你'),
    ('偏差', '偏置'),
    ('坡度', '斜率'),
    ('“你好世界”', '“Hello World”'),
    ('神经网络的“Hello World”', '神经网络的“Hello World”'),
    ('非嵌入矩阵', '反嵌入矩阵'),
    ('取消嵌入矩阵', '反嵌入矩阵'),
    ('解嵌入矩阵', '反嵌入矩阵'),
    ('代币', '词元'),
    ('重量', '权重'),
    ('屏蔽', '掩码'),
    ('掩蔽', '掩码'),
    ('注意块', '注意力块'),
    ('将 任何 函数包裹在矩阵乘积中', '把任意函数套在矩阵乘法外面'),
    ('包裹在矩阵乘积中', '套在矩阵乘法外面'),
    ('我们围绕这个和包裹一个非线性函数', '我们再给这个和套上一个非线性函数'),
    ('包裹完整表达式的 softmax 函数', '包住整个表达式的 softmax 函数'),
    # Token sense of 标记; verb/label senses are intentionally retained.
    ('每个标记', '每个词元'),
    ('这些标记', '这些词元'),
    ('称为标记', '称为词元'),
    ('标记的不同小文本块', '词元的不同小文本块'),
    ('个标记', '个词元'),
    ('后面的标记', '后面的词元'),
    ('前面的标记', '前面的词元'),
    ('后来的标记', '后来的词元'),
    ('早期的标记', '早期的词元'),
    ('标记或位置', '词元或位置'),
    ('标记进入', '词元进入'),
    ('标记数量', '词元数量'),
    ('标记子序列', '词元子序列'),
    ('标记关联', '词元关联'),
    ('标记嵌入', '词元嵌入'),
    ('标记为一行', '词元为一行'),
    # Curated wording fixes for awkward literal translations.
    ('这是一个典型的例子——神经网络的“Hello World”。', '这是一个经典例子——相当于神经网络的“Hello World”。'),
    ('从表面上看，识别手写数字的机器可能看起来并不特别令人印象深刻。毕竟，你知道如何识别数字，而且我敢打赌你甚至不会觉得这很难。例如，你可以立即看出这些都是数字三的图像：',
     '乍看之下，让机器识别手写数字似乎没什么了不起。毕竟你本来就会认数字，而且我敢说这并不难。比如，你一眼就能看出下面这些都是数字 3 的图像：'),
    ('更少的是，该向量的大小表示', '更重要的是，该向量的长度表示'),
    ('该梯度向量的长度指示了最陡坡度的陡度。', '梯度向量的长度表示最陡方向的陡峭程度。'),
    ('这可以防止你过度调整。', '这可以防止你一步迈过头。'),
    ('然后，我们围绕这个和套上一个非线性函数，例如 sigmoid 或 ReLU。', '然后，我们再给这个和套上一个非线性函数，例如 sigmoid 或 ReLU。'),
    ('许多人发现注意力机制令人困惑，因此在我们深入研究所有计算细节和矩阵乘法之前，值得考虑几个我们希望它实现的行为类型的示例。',
     '很多人觉得注意力机制难以理解，所以在深入所有计算细节和矩阵乘法之前，不妨先看几个例子，想想我们希望它能实现什么样的行为。'),
    ('只有在Transformer的下一步（注意力块）中，周围的嵌入才有机会将信息传递到鼹鼠嵌入并更新其值。',
     '只有在 Transformer 的下一步（注意力块）中，周围的嵌入才有机会把信息传给“mole”的嵌入并更新它的值。'),
    ('请解这个向量坐标', '请把这些向量坐标'),
]

# Retained English example sentences get a Chinese gloss appended once.
GLOSSES = {
    'A fluffy blue creature roamed the verdant forest.':
        '（一只毛茸茸的蓝色生物漫步在翠绿的森林里。）',
    'Therefore the murderer was...':
        '（因此，凶手是……）',
    'To date, the cleverest thinker of all time was ...':
        '（迄今为止，史上最聪明的思想家是……）',
    'To| date|,| the| cle|ve|rest| thinker| of| all| time| was ...':
        '（原句意为：迄今为止，史上最聪明的思想家是……）',
    'Michael Jordan plays basketball':
        '（迈克尔·乔丹打篮球）',
    'Can you explain...a semiconductor device...':
        '（你能解释一下……半导体器件……吗？）',
    'Can you explain...semiconductor device used...':
        '（你能解释一下……用过的半导体器件……吗？）',
}

FORBIDDEN = ['您', '偏差', '坡度', '包裹', '你好世界', '代币', '非嵌入矩阵', '取消嵌入矩阵', '解嵌入矩阵', '重量']


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def skipped(el):
    for a in [el, *el.iterancestors()]:
        if not isinstance(a.tag, str) or a.tag in HARD:
            return True
        if 'language-math' in (a.get('class') or '').split() or 'local-math' in (a.get('class') or '').split():
            return True
    return False


def apply_rules(text):
    if not text:
        return text, []
    hits = []
    for old, new in RULES:
        if old and old in text:
            count = text.count(old)
            text = text.replace(old, new)
            hits.append((old, new, count))
    return text, hits


def polish_page(slug, raw_bytes, current_bytes, write=False):
    region = main_match(current_bytes)
    main = parse(region[0])
    hits = {}
    changes = 0

    def bump(label, n):
        hits[label] = hits.get(label, 0) + n

    for el in main.iter():
        if not isinstance(el.tag, str) or skipped(el):
            continue
        for part in ['text'] + [f'tail{i}' for i in range(len(el))]:
            if part == 'text':
                value = el.text
            else:
                value = el[int(part[4:])].tail
            if not value:
                continue
            new, found = apply_rules(value)
            if new != value:
                if part == 'text':
                    el.text = new
                else:
                    el[int(part[4:])].tail = new
                changes += 1
                for old, _, n in found:
                    bump('replace:' + old, n)
        for attr in ATTRS:
            value = el.get(attr)
            if not value or value.startswith(('http://', 'https://', 'assets/')):
                continue
            new, found = apply_rules(value)
            if new != value:
                el.set(attr, new)
                changes += 1
                for old, _, n in found:
                    bump('attr:' + old, n)

    # English example sentences: append the Chinese gloss after the first matching element per location.
    glossed = 0
    for el in list(main.iter()):
        if not isinstance(el.tag, str) or el.tag not in ('em', 'strong'):
            continue
        if skipped(el):
            continue
        key = norm(el.text_content())
        gloss = GLOSSES.get(key)
        if not gloss:
            continue
        tail = el.tail or ''
        if gloss in tail:
            continue
        # Do not gloss the heading/title area or nested example wrappers that already contain a gloss.
        if any(isinstance(a.tag, str) and a.tag in ('h1', 'h2', 'h3', 'h4') for a in el.iterancestors()):
            continue
        if gloss[1:6] in (tail or ''):
            continue
        el.tail = (tail + gloss) if tail is not None else gloss
        glossed += 1
        bump('gloss:' + key, 1)

    new_main = html.tostring(main, encoding='utf-8', with_tail=False, method='html')
    result = current_bytes[:region.start()] + new_main + current_bytes[region.end():]
    verify(raw_bytes, result, slug)
    if write and result != current_bytes:
        tmp = OUT / f'.{slug}.{os.getpid()}.tmp'
        try:
            tmp.write_bytes(result)
            tmp.replace(OUT / f'{slug}.html')
        finally:
            tmp.unlink(missing_ok=True)
    return changes, glossed, hits


def audit(slug, raw_bytes, current_bytes):
    doc = html.fromstring(current_bytes, parser=html.HTMLParser(encoding='utf-8'))
    main = doc.xpath('//main')[0]
    issues = []
    for el in main.iter():
        if not isinstance(el.tag, str) or skipped(el):
            continue
        parts = [el.text] + [c.tail for c in el] + [el.get(a) for a in ATTRS]
        for txt in parts:
            if not txt:
                continue
            for term in FORBIDDEN:
                if term in txt:
                    issues.append(('term:' + term, norm(txt)[:80]))
    # English example sentences should carry a gloss somewhere near them.
    for el in main.iter():
        if not isinstance(el.tag, str) or el.tag not in ('em', 'strong'):
            continue
        key = norm(el.text_content())
        gloss = GLOSSES.get(key)
        if gloss and gloss not in (el.tail or '') and gloss not in (el.getparent().text_content() or ''):
            issues.append(('missing-gloss', key))
    # Retained token-sense 标记 audit: list remaining contexts for manual review.
    leftovers = []
    for el in main.iter():
        if not isinstance(el.tag, str) or skipped(el):
            continue
        parts = [el.text] + [c.tail for c in el]
        for txt in parts:
            if txt and '标记' in txt:
                for m in re.finditer('标记', txt):
                    leftovers.append(txt[max(0, m.start() - 12):m.start() + 16])
    return issues, leftovers


def main_cli():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--check', action='store_true')
    opts = ap.parse_args()
    report = {}
    failed = False
    for slug in SLUGS:
        raw = (B / f'{slug}.html').read_bytes()
        path = OUT / f'{slug}.html'
        current = path.read_bytes()
        if opts.check:
            issues, leftovers = audit(slug, raw, current)
            status = 'PASS' if not issues else 'FAIL'
            print(f'{slug}: {status} | issues={len(issues)} | token-marker-leftovers={len(leftovers)}')
            if issues:
                failed = True
                for term, ctx in issues[:8]:
                    print(f'   {term}: {ctx}')
            report[slug] = {'status': status, 'issues': issues, 'leftovers': leftovers}
        else:
            changes, glossed, hits = polish_page(slug, raw, current, write=True)
            report[slug] = {'changed_nodes': changes, 'glossed': glossed, 'hits': hits}
            print(f'{slug}: changed={changes} glossed={glossed} hits={sum(hits.values())}')
    if opts.check:
        sys.exit(1 if failed else 0)
    (B / 'polish-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), 'utf-8')


if __name__ == '__main__':
    main_cli()
