from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen,Request
from lxml import html
from collections import Counter
import re
B=Path(__file__).resolve().parent
BASE='https://www.3blue1brown.com'
SLUGS='neural-networks gradient-descent neural-network-analysis backpropagation backpropagation-calculus mini-llm gpt attention mlp cross-entropy diffusion-models'.split()
HEAD={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36','Accept':'text/html,*/*;q=0.8','Accept-Language':'en-US,en;q=0.9'}
def get(url):
    for i in range(2):
        try:
            with urlopen(Request(url,headers=HEAD),timeout=18) as r: return r.read()
        except Exception:
            if i: raise

def collect(s):
    p=B/(s+'.html')
    if not p.exists(): p.write_bytes(get(BASE+'/lessons/'+s))
    doc=html.fromstring(p.read_bytes(),parser=html.HTMLParser(encoding='utf-8'))
    main=doc.xpath('//main')[0]
    css=doc.xpath('//link[@rel="stylesheet"]/@href')
    print(s, 'sections', len(main.xpath('./section')), 'words',len(main.text_content().split()), 'images',len(main.xpath('.//img')), 'videos',len(main.xpath('.//video')), 'math',len(main.xpath('.//mjx-container')), 'video ids',main.xpath('.//@data-video-id'), flush=True)
    return doc
if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(collect,SLUGS))
