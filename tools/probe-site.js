const { chromium } = require('C:/Users/jax/AppData/Roaming/npm/node_modules/playwright');
(async () => {
  const browser = await chromium.launch({headless:true});
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  const slugs = ['neural-networks','gradient-descent','neural-network-analysis','backpropagation','backpropagation-calculus','mini-llm','gpt','attention','mlp','cross-entropy','diffusion-models'];
  const out = [];
  for (const slug of slugs) {
    const url = `https://www.3blue1brown.com/lessons/${slug}`;
    let resp;
    try { resp = await page.goto(url, {waitUntil:'domcontentloaded', timeout:60000}); await page.waitForTimeout(2500); } catch(e) { out.push({slug,error:e.message}); continue; }
    const info = await page.evaluate(() => {
      const main = document.querySelector('main');
      const article = document.querySelector('article') || main;
      const txt = (article?.innerText || '').replace(/\s+/g,' ').trim();
      const headings = [...document.querySelectorAll('h1,h2,h3')].map(h=>h.innerText.trim()).filter(Boolean);
      const imgs = [...document.querySelectorAll('main img')].map(i=>i.currentSrc||i.src);
      const iframes = [...document.querySelectorAll('iframe')].map(f=>f.src);
      const links = [...document.querySelectorAll('main a')].map(a=>a.getAttribute('href'));
      return {title:document.title, h1:document.querySelector('h1')?.innerText.trim(), words:txt.split(/\s+/).length, chars:txt.length, headings:headings.slice(0,50), images:imgs.length, uniqueImages:new Set(imgs).size, iframes, canvas:document.querySelectorAll('canvas').length, svg:document.querySelectorAll('svg').length, math:document.querySelectorAll('mjx-container').length, buttons:document.querySelectorAll('main button').length, textboxes:document.querySelectorAll('main input,main textarea').length, bodyClass:document.body.className, mainClass:main?.className, sampleImgs:imgs.slice(0,8), sampleLinks:[...new Set(links)].slice(0,15)};
    });
    out.push({slug,status:resp?.status(),...info});
  }
  console.log(JSON.stringify(out,null,2));
  await browser.close();
})();
