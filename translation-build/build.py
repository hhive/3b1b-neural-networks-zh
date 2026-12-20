"""Build the offline bilingual lesson site from raw and translated downloads.

The raw English pages and translated pages share the same DOM topology. Each
main element is normalized and then merged into one bilingual DOM: differing
leaf blocks are cloned into `.local-zh` / `.local-en` siblings, while shared
interactive elements (headings, summary labels, quizzes, free-response widgets,
videos and images) appear once and toggle their bilingual labels in CSS.
"""
from __future__ import annotations

import copy
import json
import os
import re
from html import escape
from urllib.parse import urldefrag, urljoin, urlsplit

from lxml import etree, html

from collect import B, BASE, SLUGS

S = B.parent / 'site'
M = json.loads((B / 'assets-map.json').read_text('utf-8'))
Q = json.loads((B / 'quizzes.json').read_text('utf-8'))

TITLES = [
    '什么是神经网络？',
    '梯度下降：神经网络如何学习',
    '分析我们的神经网络',
    '直观理解反向传播',
    '反向传播的微积分',
    '大语言模型简明入门',
    'Transformer：大语言模型背后的技术',
    '逐步理解 Transformer 的注意力',
    '大语言模型可能如何存储事实？',
    '交叉熵：为何用压缩所需的比特数衡量损失？',
    'AI 图像和视频究竟怎样生成？',
]
TITLES_EN = [
    'But what is a Neural Network?',
    'Gradient descent, how neural networks learn',
    'Analyzing our neural network',
    'Backpropagation, intuitively',
    'Backpropagation calculus',
    'Large Language Models explained briefly',
    'Transformers, the tech behind LLMs | Deep Learning Chapter 5',
    'Attention in transformers, step-by-step | Deep Learning Chapter 6',
    'How might LLMs store facts | Deep Learning Chapter 7',
    'Cross-entropy: Compression ratios as loss functions | Compression & Intelligence, part 2',
    'But how do AI images and videos actually work? | Guest video by Welch Labs',
]
T = dict(zip(SLUGS, TITLES))
TE = dict(zip(SLUGS, TITLES_EN))

CSS = ['/assets/root-CvDC8C6x.css', '/assets/Meta-DrmwqV4D.css']
MEDIA = {}
REPORT = {}
MISSING = {}

BLOCK_TAGS = set(
    'address article aside blockquote details dialog dd div dl dt fieldset '
    'figcaption figure footer form h1 h2 h3 h4 h5 h6 header hgroup hr li main '
    'nav ol p pre section table tbody td tfoot th thead tr ul video audio '
    'picture'.split()
)
CLONE_TAGS = {'p', 'li', 'figcaption', 'blockquote', 'dd', 'dt', 'div', 'td', 'th'}
MEDIA_TAGS = {'img', 'video', 'audio', 'source', 'track', 'picture', 'svg', 'canvas'}
INLINE_TAGS = {'a', 'span', 'strong', 'em', 'b', 'i', 'u', 's', 'small', 'sup', 'sub', 'mark', 'abbr'}
HEADING_TAGS = {'h2', 'h3', 'h4', 'h5', 'h6'}
SINGLE_MERGE_TAGS = INLINE_TAGS | HEADING_TAGS | {'summary'}
REF_ATTRS = ('href', 'for', 'aria-labelledby', 'aria-describedby', 'aria-controls', 'aria-owns')


def rooturl(v, source=BASE):
    return urldefrag(urljoin(source, v))[0]


def asset(v, source=BASE):
    return M.get(rooturl(v, source))


def elem(tagname, text=None, **attrs):
    e = html.Element(tagname, attrib=attrs)
    e.text = text
    return e


def replace(old, new):
    new.tail = old.tail
    old.getparent().replace(old, new)


def norm_text(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def visible_text(el):
    return norm_text(''.join(el.itertext()))


def add_class(el, *names):
    classes = (el.get('class') or '').split()
    for name in names:
        if name not in classes:
            classes.append(name)
    el.set('class', ' '.join(classes))


def strip_comments(root):
    for node in list(root.xpath('.//comment()')):
        parent = node.getparent()
        if parent is None:
            continue
        tail = node.tail or ''
        if tail:
            prev = node.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or '') + tail
            else:
                parent.text = (parent.text or '') + tail
        parent.remove(node)


def span_label(zh, en, cls=None):
    wrap = elem('span', **({'class': cls} if cls else {}))
    wrap.append(elem('span', zh, **{'class': 'local-zh'}))
    wrap.append(elem('span', en, **{'class': 'local-en'}))
    return wrap


def cover(path, video):
    a = elem(
        'a',
        href='https://www.youtube.com/watch?v=' + video,
        **{
            'class': 'local-cover',
            'aria-label': '观看原版视频（需联网）/ Watch the original video (online)',
        },
    )
    if path:
        a.append(elem('img', src=path, alt=''))
    a.append(span_label('▶ 观看原版视频 · 需联网', '▶ Watch the original video · online'))
    return a


def normalize_back_link(main):
    for link in main.xpath('.//a[contains(@href,"topic=neural-networks")]'):
        add_class(link, 'local-back-link')
        for x in link.xpath('.//span'):
            x.text = None
            for child in list(x):
                x.remove(child)
            x.append(elem('span', '神经网络', **{'class': 'local-zh'}))
            x.append(elem('span', 'Neural Networks', **{'class': 'local-en'}))


def normalize_ui_texts(main, slug):
    """Make shared controls identical across language trees."""
    # Normalize media accessibility labels so the shared media nodes stay
    # identical in both language trees.
    for img in main.xpath('.//img'):
        img.set(
            'alt',
            '课程插图 / Lesson illustration' if img.get('alt') != '' else '',
        )
    for track in main.xpath('.//track'):
        if track.get('label'):
            track.set('label', '无字幕 / No captions available')
    # Nav labels are shared bilingual links generated identically in both trees.
    nav = main.xpath('./section[contains(@class,"grid-cols-3")]')
    if nav and slug in SLUGS:
        i = SLUGS.index(slug)
        for a in nav[0].xpath('./a'):
            href = a.get('href') or ''
            key = href.split('.')[0].split('#')[0]
            if key not in T:
                continue
            is_prev = SLUGS.index(key) < i
            for el in a.xpath('./div[not(contains(@class,"absolute"))]/*[1]'):
                if 'line-clamp-2' not in (el.get('class') or '') and el.text_content().strip():
                    el.clear(keep_tail=True)
                    zh, en = ('上一课', 'Previous lesson') if is_prev else ('下一课', 'Next lesson')
                    el.append(elem('span', zh, **{'class': 'local-zh'}))
                    el.append(elem('span', en, **{'class': 'local-en'}))
                    el.set('class', 'font-sans text-lg font-medium')
        cols = nav[0].xpath('./div[not(*)]')
        if cols:
            link = elem('a', **{'class': 'local-index-link', 'href': 'index.html'})
            link.append(elem('span', '返回课程目录', **{'class': 'local-zh'}))
            link.append(elem('span', 'Back to course catalog', **{'class': 'local-en'}))
            cols[0].append(link)


def transform_main(main, slug, video, img, missing):
    """Normalize one language tree while preserving the common topology."""
    source = BASE + '/lessons/' + slug
    hero = main.xpath('./section[1]')[0]
    normalize_back_link(main)

    if video:
        placeholder = hero.xpath('./div[1]/div[contains(@class,"aspect-video")]')
        if placeholder:
            replace(placeholder[0], cover(img, video))
        else:
            hero.append(cover(img, video))

    for item in main.xpath('.//script|.//iframe|.//object|.//embed|.//link|.//base'):
        item.drop_tree()

    for e in main.iter():
        if not isinstance(e.tag, str):
            continue
        for k, v in list(e.attrib.items()):
            if k.lower().startswith('on'):
                del e.attrib[k]
            elif k in ('src', 'poster') and not v.startswith(('data:', 'assets/')):
                f = asset(v, source)
                if f:
                    e.set(k, f)
                else:
                    missing.append(v)
                    del e.attrib[k]
            elif k == 'srcset':
                del e.attrib[k]
        if e.tag == 'img':
            e.attrib.pop('tabindex', None)
            e.attrib.pop('aria-label', None)
        if e.tag == 'a' and e.get('href'):
            href = e.get('href')
            u = urlsplit(href)
            if href.startswith('#'):
                continue
            if u.scheme not in ('http', 'https', 'mailto', ''):
                e.attrib.pop('href')
                continue
            d = urlsplit(urljoin(source, href))
            key = d.path.rstrip('/').removeprefix('/lessons/')
            if d.hostname == 'www.3blue1brown.com' and d.path.startswith('/lessons/') and key in T:
                e.set('href', key + '.html' + ('#' + d.fragment if d.fragment else ''))
                e.attrib.pop('target', None)
            elif d.hostname == 'www.3blue1brown.com' and d.query == 'topic=neural-networks':
                e.set('href', 'index.html')
                e.attrib.pop('target', None)
            elif u.scheme != 'mailto':
                e.set('href', urljoin(source, href))
                e.set('target', '_blank')
                e.set('rel', 'noopener noreferrer')

    for button in main.xpath('.//button[@aria-haspopup="dialog"]'):
        if 'tab' in (button.get('role') or ''):
            continue
        a = elem(
            'a',
            href=source,
            **{
                'title': '此弹窗需在原站查看（需联网）/ View this popup on the original site (online)',
                'class': 'local-online',
                'target': '_blank',
                'rel': 'noopener noreferrer',
            },
        )
        a.text = button.text
        ident = button.get('id')
        if ident:
            a.set('id', ident)
        if button.getparent().tag == 'sup' and (button.text or '').strip().isdigit():
            ref = (button.text or '').strip()
            foot = main.xpath('.//*[@id=$v]', v='user-content-fn-' + ref)
            a.set('id', 'user-content-fnref-' + ref)
            if foot:
                a.set('href', '#' + foot[0].get('id'))
                a.set('title', f'查看脚注 {ref} / Footnote {ref}')
                a.attrib.pop('target', None)
        for child in list(button):
            button.remove(child)
            a.append(child)
        replace(button, a)

    for button in main.xpath('.//button[@aria-expanded and not(@aria-haspopup)]'):
        nxt = button.getnext()
        if nxt is not None and ('data-closed' in nxt.attrib or 'hidden' in nxt.attrib):
            det = elem('details', **{'class': 'local-details'})
            summary = elem('summary')
            summary.text = button.text
            for child in list(button):
                button.remove(child)
                summary.append(child)
            nxt.attrib.pop('hidden', None)
            nxt.set('class', 'local-details-body')
            det.append(summary)
            det.append(nxt)
            replace(button, det)

    for tablist in main.xpath('.//*[@role="tablist"]'):
        parent = tablist.getparent()
        tabs = tablist.xpath('.//*[@role="tab"]')
        panels = parent.xpath('./*[@role="tabpanel"]')
        if not panels and parent.getparent() is not None:
            panels = parent.getparent().xpath('./*[@role="tabpanel"]')
        pairs = []
        for tab in tabs:
            for panel in panels:
                if panel.get('id') == tab.get('aria-controls') or panel.get('aria-labelledby') == tab.get('id'):
                    pairs.append((tab, panel))
        if not pairs and panels:
            active = tabs[0] if tabs else None
            for tab in tabs:
                if tab.get('aria-selected') == 'true' or tab.get('data-active') is not None:
                    active = tab
                    break
            pairs.append((active, panels[0]))
        if pairs:
            for n, (tab, panel) in enumerate(pairs):
                det = elem('details', **{'class': 'local-details local-media'})
                label = ''.join(tab.itertext()).strip() if tab is not None else ''
                summary = elem('summary')
                summary.append(span_label(
                    {'Image': '图片', 'Video': '视频'}.get(label, label),
                    {'图片': 'Image', '视频': 'Video'}.get(label, label),
                ))
                panel.attrib.pop('hidden', None)
                det.append(summary)
                det.append(panel)
                parent.insert(parent.index(tablist) + 1 + n, det)
                if n == 0:
                    det.set('open', '')
            tablist.drop_tree()

    # Replace original free-response input groups with local widget slots.
    for j, ta in enumerate(main.xpath('.//textarea')):
        container = None
        node = ta
        while node is not None and node is not main:
            if node.tag == 'div' and node.getparent() is not None and node.getparent().tag == 'section':
                if node.xpath('.//button'):
                    container = node
                    break
            node = node.getparent()
        if container is None:
            raise RuntimeError(f'{slug}: free-response container not found')
        slot = elem('div', **{'class': 'local-free-slot', 'data-free-index': str(j)})
        replace(container, slot)

    # Replace original multiple-choice forms with local quiz slots.
    for j, form in enumerate(main.xpath('.//form')):
        slot = elem('div', **{'class': 'local-quiz-slot', 'data-quiz-index': str(j)})
        replace(form, slot)

    for btn in main.xpath('.//button'):
        if btn.get('role') in ('tab', 'radio'):
            continue
        label = btn.text_content().strip()
        if label in ('Show More', '显示更多', '查看更多', '展开更多', '展示更多'):
            btn.drop_tree()
        else:
            a = elem(
                'a',
                label or '在原站查看 / View on original site',
                href=source,
                target='_blank',
                rel='noopener noreferrer',
                **{
                    'class': 'local-online',
                    'title': '此交互需在原站查看（需联网）/ This interaction is available on the original site (online)',
                },
            )
            replace(btn, a)

    for e in main.xpath('.//code[contains(@class,"language-math")]'):
        math = e.text_content()
        display = 'math-display' in e.get('class', '')
        n = elem(
            'div' if display and e.getparent().tag != 'pre' else 'span',
            r'\[' + math + r'\]' if display else r'\(' + math + r'\)',
            **{'class': 'local-math ' + ('local-display' if display else 'local-inline')},
        )
        old = e.getparent() if display and e.getparent().tag == 'pre' else e
        replace(old, n)

    for e in main.xpath('.//a[contains(@href,"youtu")]'):
        if 'local-cover' not in (e.get('class') or ''):
            e.set('title', '在线视频（需联网）/ Online video (internet required)')

    normalize_ui_texts(main, slug)


def dedupe_ids(root):
    seen = set()
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        ident = node.get('id')
        if not ident:
            continue
        if ident in seen:
            n = 2
            while f'{ident}-{n}' in seen:
                n += 1
            ident = f'{ident}-{n}'
            node.set('id', ident)
        seen.add(ident)


def structure(root):
    return [(e.tag, len(e)) for e in root.iter() if isinstance(e.tag, str)]


def subtree_text_equal(a, b):
    return visible_text(a) == visible_text(b)


def is_leaf_block(el):
    if el.tag not in CLONE_TAGS:
        return False
    for child in el.iterdescendants():
        if not isinstance(child.tag, str):
            continue
        if child.tag in BLOCK_TAGS:
            return False
    return True


def class_has(el, name):
    return name in (el.get('class') or '').split()


class Merger:
    def __init__(self, slug):
        self.slug = slug
        self.id_map = {}
        self.en_roots = []
        self.warnings = []

    def scope_ids(self, el, base_self=True):
        for node in el.iter():
            if not isinstance(node.tag, str):
                continue
            if node is el and not base_self:
                continue
            ident = node.get('id')
            if ident and not ident.endswith('-en'):
                new = ident + '-en'
                node.set('id', new)
                self.id_map[ident] = new

    def rewrite_refs(self, root):
        for node in root.iter():
            if not isinstance(node.tag, str):
                continue
            for attr in REF_ATTRS:
                val = node.get(attr)
                if not val:
                    continue
                if attr == 'href' and val.startswith('#'):
                    base = val[1:]
                    if base in self.id_map:
                        node.set(attr, '#' + self.id_map[base])
                elif attr != 'href':
                    ids = val.split()
                    changed = [self.id_map.get(x, x) for x in ids]
                    if changed != ids:
                        node.set(attr, ' '.join(changed))

    def wrap_inline(self, zh, en):
        zh_span = elem('span', **{'class': 'local-zh'})
        en_span = elem('span', **{'class': 'local-en'})
        zh_span.text = zh.text
        zh.text = None
        for child in list(zh):
            zh.remove(child)
            zh_span.append(child)
        en_span.text = en.text
        for child in en:
            cloned = copy.deepcopy(child)
            self.scope_ids(cloned, base_self=True)
            en_span.append(cloned)
        zh.append(zh_span)
        zh.append(en_span)
        self.en_roots.append(en_span)

    def merge_children(self, zh, en):
        zh_children = list(zh)
        en_children = list(en)
        if len(zh_children) != len(en_children):
            raise RuntimeError(f'{self.slug}: child count mismatch in <{zh.tag}> {len(zh_children)} vs {len(en_children)}')
        for zc, ec in list(zip(zh_children, en_children)):
            if not isinstance(zc.tag, str) or not isinstance(ec.tag, str):
                continue
            if zc.tag != ec.tag:
                raise RuntimeError(f'{self.slug}: child tag mismatch {zc.tag} vs {ec.tag} in <{zh.tag}>')
            self.merge_node(zc, ec)
        # Direct text in structural containers is normally whitespace; wrap it
        # when a shared container carries differing non-whitespace text.
        zt, et = zh.text or '', en.text or ''
        if zt.strip() and norm_text(zt) != norm_text(et):
            head_zh = elem('span', zt, **{'class': 'local-zh'})
            head_en = elem('span', et, **{'class': 'local-en'})
            zh.text = None
            zh.insert(0, head_en)
            zh.insert(0, head_zh)
            self.en_roots.append(head_en)

    def merge_node(self, zh, en):
        if zh.tag == 'h1':
            return
        if zh.tag == 'div' and zh.getparent() is not None and zh.getparent().tag == 'hgroup':
            if not subtree_text_equal(zh, en):
                self.wrap_inline(zh, en)
            return
        if is_leaf_block(zh):
            if not subtree_text_equal(zh, en):
                clone = copy.deepcopy(en)
                clone.tail = None
                self.scope_ids(clone, base_self=True)
                add_class(zh, 'local-zh')
                add_class(clone, 'local-en', 'local-i18n')
                zh.addnext(clone)
                self.en_roots.append(clone)
            return
        if zh.tag in SINGLE_MERGE_TAGS:
            if not subtree_text_equal(zh, en):
                self.wrap_inline(zh, en)
            else:
                # Attribute-only differences on shared inline controls keep
                # the localized Chinese tree.
                pass
            return
        # Structural container: recursively merge children.
        self.merge_children(zh, en)


def finalize_h1(main, slug):
    h1s = main.xpath('.//h1')
    if len(h1s) != 1:
        raise RuntimeError(f'{slug}: expected one h1, found {len(h1s)}')
    h1 = h1s[0]
    for child in list(h1):
        h1.remove(child)
    h1.text = None
    h1.append(elem('span', T[slug], **{'class': 'local-zh local-title-zh'}))
    h1.append(elem('span', TE[slug], **{'class': 'local-en local-title-en'}))


def quiz_state_label():
    return span_label('检查', 'Check')


def button_label(zh, en):
    b = elem('button', type='button', **{'class': 'local-btn'})
    b.append(elem('span', zh, **{'class': 'local-zh'}))
    b.append(elem('span', en, **{'class': 'local-en'}))
    return b


def bilingual_html(zh, en):
    wrap = elem('div', **{'class': 'local-bilingual'})
    for lang, content in (('zh', zh), ('en', en)):
        box = elem('div', **{'class': 'local-' + lang})
        frag = html.fragment_fromstring(content, create_parent='div')
        box.text = frag.text
        for child in list(frag):
            frag.remove(child)
            box.append(child)
        wrap.append(box)
    return html.tostring(wrap, encoding='unicode', method='html')


def append_html_span(parent, content, cls):
    span = elem('span', **{'class': cls})
    frag = html.fragment_fromstring(content, create_parent='span')
    span.text = frag.text
    for child in list(frag):
        frag.remove(child)
        span.append(child)
    parent.append(span)
    return span


def render_quiz(slug, index, item, total):
    qid = f'{slug}-q{index + 1}'
    answer = int(item['answer'])
    wrap = elem('div', **{
        'class': 'local-quiz',
        'data-quiz-id': qid,
        'data-answer': str(answer),
        'data-state': 'unanswered',
    })
    fieldset = elem('fieldset', **{'class': 'local-quiz-fieldset'})
    legend = elem('legend', **{'class': 'local-quiz-question'})
    append_html_span(legend, item['zh']['question'], 'local-zh')
    append_html_span(legend, item['en']['question'], 'local-en')
    fieldset.append(legend)
    options = elem('div', **{'class': 'local-quiz-options'})
    for i, (zhc, enc) in enumerate(zip(item['zh']['choices'], item['en']['choices']), 1):
        label = elem('label', **{'class': 'local-quiz-option', 'data-choice': str(i)})
        radio = elem('input', type='radio', name=qid, value=str(i), **{'class': 'local-quiz-radio'})
        label.append(radio)
        text = elem('span', **{'class': 'local-option-text'})
        append_html_span(text, zhc, 'local-zh')
        append_html_span(text, enc, 'local-en')
        label.append(text)
        options.append(label)
    fieldset.append(options)
    actions = elem('div', **{'class': 'local-quiz-actions'})
    action = button_label('检查', 'Check')
    action.set('data-action', 'check')
    action.set('disabled', 'disabled')
    actions.append(action)
    status = elem('span', **{'class': 'local-quiz-status', 'aria-live': 'polite'})
    status.append(elem('span', '它会是什么呢……', **{'class': 'local-zh'}))
    status.append(elem('span', 'What could it be...', **{'class': 'local-en'}))
    actions.append(status)
    fieldset.append(actions)
    explanation = elem('div', **{'class': 'local-quiz-explanation', 'hidden': 'hidden'})
    if item['zh'].get('explanation') and item['en'].get('explanation'):
        frag = html.fragment_fromstring(bilingual_html(item['zh']['explanation'], item['en']['explanation']), create_parent='div')
        for child in list(frag):
            frag.remove(child)
            explanation.append(child)
    fieldset.append(explanation)
    wrap.append(fieldset)
    return wrap


def render_free(slug, item):
    fid = f'{slug}-free'
    wrap = elem('div', **{'class': 'local-free', 'data-free-id': fid, 'data-delay': '5000'})
    label = elem('label', **{'class': 'local-free-label', 'for': fid + '-input'})
    label.append(elem('span', item['placeholder']['zh'], **{'class': 'local-zh'}))
    label.append(elem('span', item['placeholder']['en'], **{'class': 'local-en'}))
    wrap.append(label)
    ta = elem('textarea', **{
        'id': fid + '-input',
        'class': 'local-free-input',
        'rows': '3',
        'placeholder': item['placeholder']['zh'] + ' / ' + item['placeholder']['en'],
    })
    wrap.append(ta)
    actions = elem('div', **{'class': 'local-free-actions'})
    btn = button_label('显示答案', 'Reveal')
    btn.set('data-action', 'reveal')
    btn.set('disabled', 'disabled')
    btn.set('aria-expanded', 'false')
    actions.append(btn)
    hint = elem('span', **{'class': 'local-free-hint', 'aria-live': 'polite'})
    hint.append(elem('span', '先想一想，再显示参考答案。', **{'class': 'local-zh'}))
    hint.append(elem('span', 'Think for a moment before revealing the reference answer.', **{'class': 'local-en'}))
    actions.append(hint)
    wrap.append(actions)
    answer = elem('div', **{'class': 'local-free-answer', 'hidden': 'hidden'})
    frag = html.fragment_fromstring(bilingual_html(item['answer']['zh'], item['answer']['en']), create_parent='div')
    for child in list(frag):
        frag.remove(child)
        answer.append(child)
    wrap.append(answer)
    return wrap


def fill_slots(main, slug):
    for slot in main.xpath('.//div[contains(@class,"local-quiz-slot")]'):
        idx = int(slot.get('data-quiz-index'))
        items = Q.get('questions', {}).get(slug, [])
        if idx >= len(items):
            raise RuntimeError(f'{slug}: missing quiz data for index {idx}')
        widget = render_quiz(slug, idx, items[idx], len(items))
        slot.getparent().replace(slot, widget)
    for slot in main.xpath('.//div[contains(@class,"local-free-slot")]'):
        items = Q.get('free', {})
        if slug not in items:
            raise RuntimeError(f'{slug}: missing free-response data')
        widget = render_free(slug, items[slug])
        slot.getparent().replace(slot, widget)


def add_note(main, slug, missing):
    note = elem('section', **{'class': 'local-note print:hidden'})
    link = elem('a', href=BASE + '/lessons/' + slug, target='_blank', rel='noopener noreferrer')
    link.append(elem('span', '阅读英文原文（需联网）', **{'class': 'local-zh'}))
    link.append(elem('span', 'Read the original English lesson (online)', **{'class': 'local-en'}))
    note.append(link)
    if slug in ('cross-entropy', 'diffusion-models'):
        p = elem('p')
        p.append(elem('span', '原站本页主要提供视频；本地保留原有简介，不含视频字幕。', **{'class': 'local-zh'}))
        p.append(elem('span', 'The original page mainly hosts video; this offline page keeps the lesson description and does not include video captions.', **{'class': 'local-en'}))
        note.append(p)
    p = elem('p')
    p.append(elem(
        'span',
        '中文由机器辅助翻译并经过术语与措辞校订；可切换中文、English 或双语对照阅读。课内测验与思考题已移植为本地交互，其余原站演示请回原站体验。',
        **{'class': 'local-zh'},
    ))
    p.append(elem(
        'span',
        'Chinese text is machine-assisted, with terminology and wording reviewed. Switch between 中文, English and bilingual reading. Lesson quizzes and free-response prompts run locally; other original demos remain on the original site.',
        **{'class': 'local-en'},
    ))
    note.append(p)
    if missing:
        pm = elem('p')
        pm.append(elem('span', f'{len(missing)} 项素材未缓存，请在原站查看。', **{'class': 'local-zh'}))
        pm.append(elem('span', f'{len(missing)} assets were not cached; view them on the original site.', **{'class': 'local-en'}))
        note.append(pm)
    main.insert(1, note)


def load_main(raw_bytes):
    doc = html.fromstring(raw_bytes, parser=html.HTMLParser(encoding='utf-8'))
    return doc.xpath('//main')[0]


def count_formulas(main):
    text = ''.join(main.itertext())
    return len(re.findall(r'\\\([\s\S]+?\\\)', text)) + len(re.findall(r'\\\[[\s\S]+?\\\]', text))


def build_lesson(i, slug):
    raw_bytes = (B / f'{slug}.html').read_bytes()
    zh_bytes = (B / 'translated' / f'{slug}.html').read_bytes()
    raw_main_src = load_main(raw_bytes)
    zh_main = load_main(zh_bytes)

    video = re.search(r'youtube\.com/embed/([\w-]{11})', raw_bytes.decode('utf-8', 'replace'))
    video = video[1] if video else None
    img = asset(f'https://img.youtube.com/vi/{video}/maxresdefault.jpg') if video else None
    if not img:
        candidates = raw_main_src.xpath('./section[1]/div[1]/img/@src')
        img = asset(candidates[0], BASE + '/lessons/' + slug) if candidates else None
    MEDIA[slug] = img
    missing = []
    MISSING[slug] = missing

    en_main = load_main(raw_bytes)
    strip_comments(en_main)
    strip_comments(zh_main)
    transform_main(en_main, slug, video, img, missing)
    # The translated tree gets its own missing list so asset failures are
    # reported once, from the raw tree.
    zh_missing = []
    transform_main(zh_main, slug, video, img, zh_missing)
    dedupe_ids(en_main)
    dedupe_ids(zh_main)

    if structure(zh_main) != structure(en_main):
        raise RuntimeError(f'{slug}: transformed topology mismatch')
    if zh_main.xpath('.//form|.//textarea|.//script|.//iframe') or en_main.xpath('.//form|.//textarea|.//script|.//iframe'):
        raise RuntimeError(f'{slug}: interactive/source node left in normalized tree')

    merger = Merger(slug)
    merger.merge_node(zh_main, en_main)
    finalize_h1(zh_main, slug)
    for root in merger.en_roots:
        merger.rewrite_refs(root)
    fill_slots(zh_main, slug)
    add_note(zh_main, slug, missing)

    body = html.tostring(zh_main, encoding='unicode', method='html')
    page = render(T[slug], body, 'home')
    (S / f'{slug}.html').write_text(page, 'utf-8')
    REPORT[slug] = {
        'title': T[slug],
        'title_en': TE[slug],
        'images': len(zh_main.xpath('.//img')),
        'animations': len(zh_main.xpath('.//video')),
        'formulas': count_formulas(zh_main),
        'quizzes': len(zh_main.xpath('.//*[contains(@class,"local-quiz") and not(contains(@class,"local-quiz-"))]')),
        'free': len(zh_main.xpath('.//*[contains(@class,"local-free") and not(contains(@class,"local-free-"))]')),
        'zh_blocks': len(zh_main.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " local-zh ")]')),
        'en_blocks': len(zh_main.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " local-en ")]')),
        'missing': missing,
    }


def render(title, body, page_type='lesson'):
    head_script = (
        '<script>(function(){var ok=["zh","en","both"];var v="zh";try{var s=localStorage.getItem("3b1b-local-lang");if(ok.indexOf(s)>=0)v=s;}catch(e){}document.documentElement.setAttribute("data-lang",v);})();</script>'
    )
    header = (
        '<header class="local-header">'
        '<div class="local-header-start">'
        '<a class="local-brand" href="index.html"><span class="local-mark" aria-hidden="true">◉</span> 3Blue1Brown</a>'
        '<a class="local-home-link" href="index.html"><span class="local-zh">神经网络 · 课程目录</span><span class="local-en">Neural Networks · Course catalog</span></a>'
        '</div>'
        '<div class="local-lang" role="group" aria-label="显示语言 / Display language">'
        '<button type="button" data-set-lang="zh" aria-pressed="true">中文</button>'
        '<button type="button" data-set-lang="en" aria-pressed="false">English</button>'
        '<button type="button" data-set-lang="both" aria-pressed="false">双语对照</button>'
        '</div>'
        '</header>'
    )
    footer = (
        '<footer class="local-footer">'
        '<a href="index.html"><span class="local-zh">课程目录</span><span class="local-en">Course catalog</span></a>'
        '<p><span class="local-zh">原作：Grant Sanderson / 3Blue1Brown 及各课所列贡献者。非官方中文学习版。</span>'
        '<span class="local-en">Original lessons: Grant Sanderson / 3Blue1Brown and contributors listed in each lesson. Unofficial bilingual study edition.</span></p>'
        '</footer>'
    )
    return (
        '<!doctype html><html lang="zh-CN" data-lang="zh"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        '<title>' + escape(title) + ' · 3Blue1Brown 中文学习版</title>'
        + head_script
        + ''.join(f'<link rel="stylesheet" href="{asset(c)}">' for c in CSS)
        + '<link rel="stylesheet" href="offline.css">'
        + '<script defer src="offline.js"></script>'
        + '<script defer src="assets/mathjax/tex-svg-full.js"></script>'
        + '</head><body>' + header + body + footer + '</body></html>'
    )


def build_index():
    items = []
    for i, slug in enumerate(SLUGS):
        media = MEDIA[slug]
        tag_zh = '原站视频课' if i >= 9 else '视频 + 图文' if slug != 'neural-network-analysis' else '图文补充'
        tag_en = 'Original video lesson' if i >= 9 else 'Video + article' if slug != 'neural-network-analysis' else 'Article supplement'
        img = f'<img src="{media}" alt="" loading="lazy">' if media else ''
        items.append(
            f'<li><a href="{slug}.html">' + img +
            f'<div><small>{i + 1:02d}　<span class="local-zh">{tag_zh}</span><span class="local-en">{tag_en}</span></small>'
            f'<h2><span class="local-zh">{escape(T[slug])}</span><span class="local-en">{escape(TE[slug])}</span></h2></div></a></li>'
        )
    intro = (
        '<main class="local-home">'
        '<div class="local-intro">'
        '<div class="local-kicker">3BLUE1BROWN / <span class="local-zh">神经网络离线学习版</span><span class="local-en">Neural Networks offline study edition</span></div>'
        '<h1><span class="local-zh">神经网络</span><span class="local-en">Neural Networks</span></h1>'
        '<p><span class="local-zh">从手写数字识别开始，走到反向传播、Transformer 和注意力机制；支持中文、English 与双语对照阅读，课内测验可在本地完成。</span>'
        '<span class="local-en">From handwritten digit recognition to backpropagation, transformers and attention. Read in Chinese, English or bilingual mode, with local interactive quizzes.</span></p>'
        '<a href="neural-networks.html"><span class="local-zh">从第一课开始 →</span><span class="local-en">Start with lesson 1 →</span></a>'
        '</div>'
        '<div class="local-catalog">'
        '<h2><span class="local-zh">课程目录</span><span class="local-en">Course catalog</span></h2>'
        '<p><span class="local-zh">沿原站顺序收录 11 页。正文、插图、公式、课内动画与测验可在本地离线使用；外嵌视频与原站其他交互需要联网。</span>'
        '<span class="local-en">Eleven pages in the original lesson order. Text, illustrations, formulas, in-page animations and quizzes work offline; external videos and other original interactions need the network.</span></p>'
        '<ol>' + ''.join(items) + '</ol></div></main>'
    )
    (S / 'index.html').write_text(render('神经网络', intro, 'home'), 'utf-8')
    REPORT['index'] = {'title': '神经网络 / Neural Networks', 'pages': len(SLUGS)}


def main():
    S.mkdir(exist_ok=True)
    for i, slug in enumerate(SLUGS):
        build_lesson(i, slug)
    build_index()
    (S / 'verification.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), 'utf-8')
    print(json.dumps(REPORT, ensure_ascii=False))


if __name__ == '__main__':
    main()
