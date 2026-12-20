const { chromium } = require('C:/Users/jax/AppData/Roaming/npm/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({headless:true}); const page=await browser.newPage({viewport:{width:1440,height:1000}});
 const reqs=[];
 page.on('response', r=>{ const u=r.url(); const ct=r.headers()['content-type']||''; if(!/google-analytics|googletagmanager|youtube|fonts\.gstatic|cdn\.jsdelivr/.test(u)) reqs.push({status:r.status(),ct:ct.split(';')[0],url:u}); });
 await page.goto('https://www.3blue1brown.com/lessons/neural-networks',{waitUntil:'domcontentloaded',timeout:60000}); await page.waitForTimeout(4000);
 console.log(JSON.stringify(reqs,null,2));
 await browser.close();
})();
