"""Translate the eleven downloaded 3Blue1Brown lessons in place under translated/.

Usage: python localize.py [SLUG ...] [--workers N] [--cache PATH] [--audit]
Raw downloads are read-only. SQLite resumes successful requests; the default
cache lives outside the build tree. --audit checks existing outputs offline.
Run polish.py after regenerating translations to apply reviewed wording rules.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lxml import html

BASE = Path(__file__).resolve().parent
TITLES = {
    'neural-networks': '神经网络究竟是什么？',
    'gradient-descent': '梯度下降：神经网络如何学习',
    'neural-network-analysis': '分析我们的神经网络',
    'backpropagation': '直观理解反向传播',
    'backpropagation-calculus': '反向传播的微积分推导',
    'mini-llm': '几分钟了解大语言模型',
    'gpt': 'Transformer：大语言模型背后的技术 | 深度学习第 5 章',
    'attention': '逐步理解 Transformer 中的注意力机制 | 深度学习第 6 章',
    'mlp': '大语言模型可能如何存储事实？ | 深度学习第 7 章',
    'cross-entropy': '交叉熵：用压缩比构造损失函数 | 压缩与智能（第 2 部分）',
    'diffusion-models': 'AI 图像和视频究竟是怎么生成的？ | Welch Labs 客座视频',
}
ENDPOINT = 'https://clients5.google.com/translate_a/t?'
QUERY = [('client', 'dict-chrome-ex'), ('sl', 'en'), ('tl', 'zh-CN')]
HEAD = {'User-Agent': 'Mozilla/5.0 Chrome/131.0', 'Accept': 'application/json'}
VERSION = 'zh-v1'
MAIN = re.compile(rb'<main(?=[\s>])[^>]*>.*?</main\s*>', re.I | re.S)
BLOCKS = set('p h1 h2 h3 h4 h5 h6 li figcaption blockquote td th dt dd summary label button a dd caption'.split())
HARD = set('script style svg math mjx-container mjx-assistive-mml code pre kbd samp textarea input img video audio source track iframe picture noscript option time'.split())
ATTR = {'placeholder', 'title', 'aria-label', 'alt', 'label'}
EN = re.compile(r'[A-Za-z]')
ZH = re.compile(r'[\u3400-\u9fff]')
MARK = re.compile(r'\[\s*XQ\s*(\d{3,})\s*X\s*\]', re.I)
WORDS = ('Grant Sanderson|Josh Pullen|Justin Sun|Stephen Welch|Welch Labs|Kevin Pluck|Lisha Li|'
         'Amplify Partners|Andrej Karpathy|Chris Ola|Britt Cruz|The Art of the Problem|'
         'Michael Jordan|Micheal Jordan|Michael|Micheal|Jordan|Harry Potter|Snape|'
         'Attention is All You Need|Johnson-Lindenstrauss|3Blue1Brown|3blue1brown|'
         r'GPT(?:-[\d.]+)?|OpenAI|MNIST|ReLU|Sigmoid|LLMs?|CLIP|YouTube|PyTorch|TensorFlow')
EXAMPLES = ('A fluffy blue creature roamed the verdant forest.', 'To date, the cleverest thinker of all time was ...',
            'To| date|,| the| cle|ve|rest| thinker| of| all| time| was ...',
            'Michael Jordan plays basketball', 'Michael Jordan plays the sport of ___',
            'Therefore the murderer was...', 'they crashed the', 'fluffy creature', 'fluffy blue creature',
            'fluffy', 'blue', 'creature', 'verdant', 'bank', 'river', 'riverbank', 'mole', 'tower',
            'Eiffel', 'cats', 'cat', 'woman', 'man', 'king', 'queen', 'Professor', 'basketball',
            'Italy', 'Germany', 'Hitler', 'Mussolini')
QUOTED_WORD = '|'.join(re.escape(x) for x in sorted(EXAMPLES, key=len, reverse=True))
LITERAL = re.compile(r'https?://[^\s<>]+|\$\$[\s\S]+?\$\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\]|(?<!\$)\$(?=\S)[^$\n]+?\$(?!\d)|'
                     r'\\[A-Za-z]+(?:\{[^{}]*\})?(?:[\^_][\w{}]+)?|\b[A-Za-z][\w]*[_^][A-Za-z0-9_{}]+\b|'
                     r'_{3,}|(?<![\w])(?:' + QUOTED_WORD + r')(?=[\"“”])|(?<![\w])(?:' + WORDS + r')(?![\w])', re.I)
RANKING = re.compile(r'(?:[A-Z]\s*[><=≥≤]\s*)+[A-Z]')
FORMULA = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_{}^.+*/ -]*\s?[=×·]\s?[A-Za-z0-9_{}^.+*/ -]+')
DATE = re.compile(r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}, \d{4}')
ATOMIC = {'source':'源代码', 'lesson':'课程讲解：', 'text adaptation':'文字改编：', ' by':'',
          'chapter':'第', 'neural networks':'神经网络', 'show more':'展开更多', 'show less':'收起',
          'thanks':'致谢', 'image':'图片', 'video':'视频', 'reveal':'显示答案', 'questions':'问题',
          'answers':'答案', 'nouns':'名词', 'view image in fullscreen':'全屏查看图片',
          'no captions available':'无字幕', 'next lesson':'下一课', 'previous lesson':'上一课',
          'what could it be...':'答案会是什么……', 'token':'词元', 'weight':'权重', 'embedding':'嵌入',
          'later, earlier':'靠后、靠前', 'earlier, later':'靠前、靠后', 'noun, adjective':'名词、形容词',
          'adjective, noun':'形容词、名词', 'correction:':'更正：'}
TERM = {'损耗函数':'损失函数', '损耗':'损失', '成本函数':'代价函数', '费用函数':'代价函数',
        '词标记':'词元', '标记化':'分词', '令牌':'词元', '代币':'词元', '词嵌入向量':'词嵌入向量',
        '点乘积':'点积', '点乘':'点积', '标量积':'点积', '活化函数':'激活函数',
        '激活度':'激活值', '神经元的激活是':'神经元的激活值是', '隐藏图层':'隐藏层',
        '您':'你', '偏差':'偏置', '坡度':'斜率', '重量':'权重',
        '反向传递算法':'反向传播算法', '反传算法':'反向传播算法', '嵌入矩阵':'嵌入矩阵',
        '整流线性单元':'修正线性单元', '非嵌入矩阵':'反嵌入矩阵',
        '取消嵌入矩阵':'反嵌入矩阵', '解嵌入矩阵':'反嵌入矩阵',
        '网路':'网络', '变换器':'Transformer', '转换器':'Transformer', '变压器':'Transformer',
        '变形金刚':'Transformer', '反向传播的数学':'反向传播的数学原理',
        '代价函数梯度':'代价函数的梯度', '神经网络学习背后的算法':'让神经网络学会调整参数的算法',
        'LLMs 的轻量级介绍':'简要介绍大语言模型', '将文本转换为图像的数学':'文本生成图像背后的数学',
        '大型语言模型':'大语言模型', '对数几率值':'logit 值', '逻辑值':'logit 值',
        '平方和误差':'误差平方和'}


# Reviewed wording for selected blocks, indexed by their exact original slots.
REVIEWED = {
    ('An overview of what a neural network is, introduced in the context of recognizing hand-written digits.',):
        ('以识别手写数字为例，介绍什么是神经网络。',),
    ("Although it does generally work, it requires a bit of coaxing to get there. In particular, the digit images it receives need to be centered and about the right size, which is why there's a pre-processing step before the digit image gets passed along to the neural network.", '', '1', '', ''):
        ('要让它识别得准，还得做点准备：输入的数字图像必须居中，大小也要合适。所以，图像送入神经网络之前会先经过预处理。', '', '1', '', ''),
    ("The hard assumption here is that you've read ", 'the previous part', ", giving an intuitive walkthrough of the backpropagation algorithm. Here, we get a bit more formal and dive into the relevant calculus. It's normal for this to be a little confusing, so be sure to pause and ponder throughout."):
        ('本课假定你已经读过', '上一课', '，对反向传播算法有了直观认识。这里，我们会进一步用微积分推导它。遇到一时想不通的地方很正常，不妨停下来想一想。'),
    ('The machine, after being fed ', 'Can you explain...a semiconductor device...', ', predicts the word ', 'used', '.'):
        ('把这段文字输入模型：“', 'Can you explain...a semiconductor device...', '”，它预测下一个词是“', 'used', '”。'),
    ('The machine, after being fed ', 'Can you explain...semiconductor device used...', ', predicts the word ', 'to', '.'):
        ('接着输入：“', 'Can you explain...semiconductor device used...', '”，它预测下一个词是“', 'to', '”。'),
    ('A visual introduction to transformers. This chapter focuses on the overall structure, and word embeddings',):
        ('用图解认识 Transformer。本章重点介绍整体架构和词嵌入。',),
    ('Demystifying attention, the key mechanism inside transformers and LLMs.',):
        ('拆解注意力机制，理解它在 Transformer 和大语言模型中的作用。',),
    ('A lightweight intro to LLMs, laying the foundation for the following lessons.',):
        ('简要介绍大语言模型，为后续课程打下基础。',),
    ('Source',): ('源代码',),
}


def normal(txt):
    for old, new in TERM.items():
        txt = txt.replace(old, new)
    txt = re.sub(r'(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff，。！？：；、])', '', txt)
    return txt.strip()


def skip(e):
    tag = e.tag
    return (not isinstance(tag, str) or tag in HARD or tag.startswith('mjx-') or
            'language-math' in e.get('class','').split())


def part_of_example(e, val):
    return (e.tag in {'em','strong'} and val.lower() in {x.lower() for x in EXAMPLES}) or val in EXAMPLES[:7]


def useful(s):
    s = s.strip()
    return bool(EN.search(s) and not (LITERAL.fullmatch(s) or RANKING.fullmatch(s) or
                (FORMULA.fullmatch(s) and not re.search(r'[A-Za-z]{3,} [A-Za-z]{3,}', s))))


@dataclass
class Slot:
    el: object
    loc: str
    before: str
    preserve: bool = False

    def set(self, value):
        if self.loc in {'text', 'tail'}:
            setattr(self.el, self.loc, value or None)
        else:
            self.el.set(self.loc, value)

    def apply(self, translated):
        start = self.before[:len(self.before)-len(self.before.lstrip())]
        end = self.before[len(self.before.rstrip()):]
        self.set(start + normal(translated) + end)


class Recipe:
    def __init__(self, root):
        self.root = root
        self.slots = []
        self.markers = []
        self.wire = []
        self.locations = []
        self._walk(root)
        self.query = ''.join(self.wire).strip()

    def _marker(self, occurrence):
        self.markers.append(occurrence)
        self.wire.append(f'[XQ{len(self.markers):03}X]')

    def _slot(self, el, loc, example=False):
        text = getattr(el, loc) or ''
        hold = bool(text.strip() and (example or not useful(text)))
        idx = len(self.slots)
        self.slots.append(Slot(el, loc, text, hold))
        self.locations.append(idx)
        if hold:
            self._marker((idx, text.strip()))
            self.locations.append(idx)
            return
        pos = 0
        for hit in LITERAL.finditer(text):
            self.wire.append(re.sub(r'\s+', ' ', text[pos:hit.start()]))
            self._marker((idx, hit[0]))
            self.locations.append(idx)
            pos = hit.end()
        self.wire.append(re.sub(r'\s+', ' ', text[pos:]))

    def _walk(self, el):
        self._slot(el, 'text', part_of_example(el, (el.text or '').strip()))
        for ch in el:
            # Before/after each marker is a distinct text position. Tags, comments,
            # media, SVG, and TeX never pass through the translation service.
            self._marker(None)
            if not skip(ch):
                self._walk(ch)
                self._marker(None)
            self._slot(ch, 'tail')

    def decode(self, out):
        reviewed = REVIEWED.get(tuple(s.before for s in self.slots))
        if reviewed is not None:
            return reviewed
        if out is None:
            return None
        hits = list(MARK.finditer(out))
        if [int(m[1]) for m in hits] != list(range(1, len(self.markers)+1)):
            return None
        vals = ['' for _ in self.slots]
        start = 0
        for n, loc in enumerate(self.locations):
            hit = hits[n] if n < len(hits) else None
            s = out[start:hit.start()] if hit else out[start:]
            vals[loc] += s
            if hit:
                start = hit.end()
                restore = self.markers[n]
                if restore:
                    idx, literal = restore
                    vals[idx] += literal
        for sl, val in zip(self.slots, vals):
            if (not sl.before.strip() or sl.preserve) and val.strip() != sl.before.strip():
                return None
            # Do not silently blank or move the semantic contents of an inline link/emphasis.
            if useful(sl.before) and not sl.preserve and not val.strip():
                return None
        if not ZH.search(''.join(vals)):
            return None
        return vals


def own_text(e):
    return bool(e.text and useful(e.text)) or any(c.tail and useful(c.tail) for c in e)


def create_plan(main):
    recipes, nodes = [], []
    def walk(e):
        if skip(e):
            return
        if e.xpath('boolean(./h2[@id="thanks"])'):
            # The thanks section contains a huge list of patrons, all retained.
            for ch in e.xpath('./h2|./p|.//button'):
                walk(ch)
            return
        for k in ATTR.intersection(e.attrib):
            src = e.get(k)
            if useful(src):
                nodes.append(Slot(e, k, src))
        if e.tag == 'h1':
            return
        if e.tag in BLOCKS and not any(not skip(x) and x.tag in BLOCKS-{'button','a'} for x in e.iterdescendants()):
            r = Recipe(e)
            if any(not s.preserve and useful(s.before) for s in r.slots):
                if len(r.query) >= 3500 or any(DATE.fullmatch(s.before.strip()) for s in r.slots):
                    nodes.extend(s for s in r.slots if not s.preserve and useful(s.before))
                else:
                    recipes.append(r)
            for child in e.iterdescendants():
                if not skip(child) and not any(skip(a) for a in child.iterancestors() if a is not e and a is not main and a.tag != 'html'):
                    for k in ATTR.intersection(child.attrib):
                        src = child.get(k)
                        if useful(src):
                            nodes.append(Slot(child,k,src))
            return
        if own_text(e):
            if useful(e.text or '') and not part_of_example(e, (e.text or '').strip()):
                nodes.append(Slot(e, 'text', e.text))
            for c in e:
                if useful(c.tail or ''):
                    nodes.append(Slot(c, 'tail', c.tail))
        for ch in e:
            walk(ch)
    walk(main)
    # Attributes of ignored subtrees may still be meaningful; never touch internal SVG/TeX attributes.
    for el in main.xpath('.//img|.//textarea|.//track'):
        for k in ATTR.intersection(el.attrib):
            if useful(el.get(k)):
                nodes.append(Slot(el, k, el.get(k)))
    return recipes, nodes


def node_query(source):
    literals = []
    def mask(m):
        literals.append(m[0])
        return f'[XQ{len(literals):03}X]'
    return LITERAL.sub(mask, re.sub(r'\s+', ' ', source.strip())), literals


def node_decode(out, literals, source):
    if out is None:
        return None
    seen = [int(x) for x in MARK.findall(out)]
    # Single text node may reorder name references but must retain each literal once.
    if sorted(seen) != list(range(1, len(literals)+1)):
        return None
    out = MARK.sub(lambda m: literals[int(m[1])-1], out)
    return out if ZH.search(out) and out != source else None


def deterministic(source):
    s = source.strip()
    if source == ' by':
        return ''
    if DATE.fullmatch(s):
        d = datetime.strptime(s, '%b %d, %Y')
        return f'{d.year}年{d.month}月{d.day}日'
    if (m := re.fullmatch(r'Back to reference (\d+)', s)):
        return '返回脚注引用 ' + m[1]
    return ATOMIC.get(s.lower())


def url_for(qs):
    return ENDPOINT + urlencode(QUERY + [('q', q) for q in qs])


def batches(qs):
    group = []
    for q in qs:
        if group and (len(url_for([*group, q])) > 5200 or len(group) >= 20):
            yield group
            group = []
        group.append(q)
    if group:
        yield group


def fetch(qs, final=False):
    for n in range(3):
        try:
            with urlopen(Request(url_for(qs), headers=HEAD), timeout=16) as res:
                result = json.load(res)
            if not isinstance(result, list) or len(result) != len(qs) or not all(isinstance(x,str) and x.strip() for x in result):
                raise ValueError('unexpected response shape')
            return dict(zip(qs, result)), []
        except (OSError, ValueError) as exc:
            state = getattr(exc, 'code', None)
            if (state in (400, 413, 414) or isinstance(exc, ValueError)) and len(qs) > 1:
                mid = len(qs)//2
                a, ae = fetch(qs[:mid], final)
                b, be = fetch(qs[mid:], final)
                return {**a, **b}, ae+be
            if n == 2 or state in (400, 403, 404, 413, 414):
                return {}, [(len(qs), str(exc))]
            time.sleep(1.2*(n+1))
    raise AssertionError('unreachable')


def resolve(db, pool, queries, phase):
    found = {}
    for q in dict.fromkeys(queries):
        row = db.execute('SELECT output FROM pairs WHERE version=? AND input=?', (VERSION,q)).fetchone()
        found[q] = row[0] if row else None
    missing = list(batches(q for q,v in found.items() if v is None))
    print(f'{phase}: {len(found)} unique, {len(missing)} uncached batches', flush=True)
    fs = [pool.submit(fetch, group) for group in missing]
    errors = Counter()
    for i,f in enumerate(as_completed(fs), 1):
        results, failures = f.result()
        found.update(results)
        with db:
            db.executemany('INSERT OR REPLACE INTO pairs VALUES (?,?,?)', ((VERSION,q,v) for q,v in results.items()))
        for count, err in failures:
            errors[err] += count
        if i % 12 == 0 or i == len(fs):
            print(f'{phase}: {i}/{len(fs)} batches returned', flush=True)
    if errors:
        print(f'{phase} failed queries: {dict(errors)}', file=sys.stderr, flush=True)
    return found


def main_match(raw):
    matches = list(MAIN.finditer(raw))
    if len(matches) != 1:
        raise ValueError(f'expected one raw <main> region, found {len(matches)}')
    return matches[0]


def parse(raw):
    node = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', remove_comments=False))
    if node.tag != 'main':
        raise ValueError('parser did not produce <main>')
    return node


def patch_title(main, title):
    (h1,) = main.xpath('.//h1')
    chars = h1.xpath('.//span[contains(@class,"_stroke-type_")]')
    if chars and len(chars) >= len(title):
        for i,c in enumerate(chars):
            c.text = title[i:i+1] or None
    elif not chars and len(h1) == 1 and h1[0].tag == 'a' and len(h1[0]) == 0:
        h1[0].text = title
    else:
        raise ValueError(f'unexpected h1 markup or insufficient character spans: {len(chars)}')
    for chapter in main.xpath('.//hgroup/div[starts-with(text(),"Chapter")]'):
        if len(chapter) == 1 and re.fullmatch(r'\d+', chapter[0].tail or ''):
            chapter.text = '第 '
            chapter[0].tail += ' 章'
        else:
            raise ValueError('unexpected chapter markup')


def topology(main):
    return [(e.tag, {k:v for k,v in e.attrib.items() if k not in ATTR}, len(e)) for e in main.iter()]


def protected(main):
    return [html.tostring(e, encoding='unicode', with_tail=False) for e in main.iter()
            if e.tag in {'pre','code','math','mjx-container','svg','script','style'}]


def verify(raw, output, slug):
    a, b = main_match(raw), main_match(output)
    if raw[:a.start()] != output[:b.start()] or raw[a.end():] != output[b.end():]:
        raise ValueError(f'{slug}: bytes outside main changed')
    source, dest = parse(a[0]), parse(b[0])
    if topology(source) != topology(dest):
        raise ValueError(f'{slug}: element structure or structural attributes changed')
    if protected(source) != protected(dest):
        raise ValueError(f'{slug}: TeX, code or protected subtree changed')
    if dest.xpath('string(.//h1)') != TITLES[slug]:
        raise ValueError(f'{slug}: title mismatch')
    for e in dest.iter():
        for txt in [e.tail or '', e.text or '', *e.attrib.values()]:
            if MARK.search(txt):
                raise ValueError(f'{slug}: marker leaked')
    return dest


def app(opts):
    files = []
    out_dir = BASE / 'translated'
    for slug in opts.slugs or TITLES:
        raw = (BASE / f'{slug}.html').read_bytes()
        target = out_dir / f'{slug}.html'
        if opts.audit:
            m = verify(raw, target.read_bytes(), slug)
            print(f'{slug}: PASS | p={len(m.xpath(".//p"))} | protected={len(protected(m))} | 汉字={len(ZH.findall(m.text_content()))}')
        else:
            match = main_match(raw)
            m = parse(match[0])
            patch_title(m, TITLES[slug])
            r, n = create_plan(m)
            files.append((slug, raw, target, match, m, r, n, Counter()))
    if opts.audit:
        return 0
    opts.cache.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(opts.cache, timeout=30) as db, ThreadPoolExecutor(max_workers=opts.workers) as pool:
        db.execute('CREATE TABLE IF NOT EXISTS pairs (version TEXT, input TEXT, output TEXT, PRIMARY KEY(version,input))')
        lookup = resolve(db,pool,(r.query for _,_,_,_,_,rs,_,_ in files for r in rs),'blocks')
        node_jobs = []
        for slug,_,_,_,_,recipes,nodes,tally in files:
            for r in recipes:
                vals = r.decode(lookup[r.query])
                if vals is None:
                    tally['block_fallback'] += 1
                    nodes.extend(s for s in r.slots if not s.preserve and useful(s.before))
                    continue
                tally['blocks'] += 1
                for s,v in zip(r.slots, vals):
                    reviewed_punctuation = s.before.strip() == '.' and v == '”。'
                    if s.before.strip() and (not s.preserve or reviewed_punctuation):
                        s.apply(v)
                        tally['block_slots'] += 1
            for s in nodes:
                manual = deterministic(s.before)
                if manual is not None:
                    if s.loc != 'tail' and s.before.rstrip() == '第':
                        continue
                    s.apply(manual)
                    tally['local_slots'] += 1
                else:
                    q,literals = node_query(s.before)
                    if useful(s.before) and EN.search(MARK.sub('',q)):
                        node_jobs.append((slug,s,q,literals,tally))
        lookup = resolve(db,pool,(item[2] for item in node_jobs),'nodes')
        for slug,s,q,literals,tally in node_jobs:
            result = node_decode(lookup[q],literals,s.before)
            if result is None:
                tally['retained_english'] += 1
                print(f'REVIEW {slug} {s.loc}: {s.before.strip()[:125]}', flush=True)
            else:
                s.apply(result)
                tally['node_slots'] += 1
    out_dir.mkdir(exist_ok=True)
    for slug,raw,target,match,m,_,_,tally in files:
        new_main = html.tostring(m, encoding='utf-8', with_tail=False, method='html')
        result = raw[:match.start()] + new_main + raw[match.end():]
        verify(raw,result,slug)
        # A temporary sibling is needed for atomic replacement, and is always cleaned up.
        tmp = target.with_name(f'.{target.name}.{os.getpid()}.tmp')
        try:
            tmp.write_bytes(result)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        print(f'{slug}: {json.dumps(tally, sort_keys=True)} -> {target}', flush=True)
    return int(any(tally['retained_english'] for *_,tally in files))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('slugs', nargs='*', metavar='SLUG')
    p.add_argument('--workers', type=int, default=5)
    p.add_argument('--cache', type=Path, default=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.cache')/'3b1b-zh'/'translation.sqlite3')
    p.add_argument('--audit', action='store_true')
    opts = p.parse_args()
    if not 1 <= opts.workers <= 12 or any(s not in TITLES for s in opts.slugs) or len(set(opts.slugs)) != len(opts.slugs):
        p.error('use unique lesson slugs and 1–12 workers')
    sys.exit(app(opts))
