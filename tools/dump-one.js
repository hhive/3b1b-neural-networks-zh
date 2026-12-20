const { chromium } = require('C:/Users/jax/AppData/Roaming/npm/node_modules/playwright');
const fs = require('fs'); const path = require('path');
(async () => {
  const browser = await chromium.launch({headless:true});
  const page = await browser.newPage({viewport:{width:1440,height:1000}});
  await page.goto('https://www.3blue1brown.com/lessons/neural-networks', {waitUntil:'domcontentloaded', timeout:60000});
  await page.waitForTimeout(3000);
  await page.evaluate(async () => { for (let y=0; y<document.documentElement.scrollHeight; y+=700) { window.scrollTo(0,y); await new Promise(r=>setTimeout(r,120)); } window.scrollTo(0,0); });
  await page.waitForTimeout(1500);
  const dir = path.join(__dirname,'..','source','raw'); fs.mkdirSync(dir,{recursive:true});
  const html = await page.evaluate(() => '<!DOCTYPE html>\n' + document.documentElement.outerHTML);
  fs.writeFileSync(path.join(dir,'neural-networks.html'), html);
  const meta = await page.evaluate(() => ({
    styleTags:[...document.querySelectorAll('style')].map(s=>({id:s.id,len:s.textContent.length,start:s.textContent.slice(0,120)})),
    css:[...document.querySelectorAll('link[rel=stylesheet]')].map(l=>l.href),
    articleChildren:[...document.querySelectorAll('main.striped > *')].map(e=>({tag:e.tagName,cls:e.className.slice(0,140),id:e.id,text:(e.innerText||'').replace(/\s+/g,' ').slice(0,100)})).slice(0,80),
    special:[...document.querySelectorAll('main [class*=lesson], main [class*=interactive], main [class*=p5], main [class*=canvas]')].slice(0,30).map(e=>({tag:e.tagName,cls:String(e.className).slice(0,200),attrs:[...e.attributes].filter(a=>a.name.startsWith('data-')).map(a=>[a.name,a.value.slice(0,80)])})),
    resources:performance.getEntriesByType('resource').map(r=>r.name).filter(u=>/\.(css|woff2?|png|jpe?g|svg|webp|gif|mp4|webm)(\?|$)/i.test(u)).slice(0,300)
  }));
  fs.writeFileSync(path.join(dir,'neural-networks.meta.json'), JSON.stringify(meta,null,2));
  console.log('html bytes', html.length, 'styles', meta.styleTags.length, 'css', meta.css.length, 'article children', meta.articleChildren.length);
  console.log(JSON.stringify(meta.articleChildren,null,2));
  await browser.close();
})();


