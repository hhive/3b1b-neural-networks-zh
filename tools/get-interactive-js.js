const { chromium } = require('C:/Users/jax/AppData/Roaming/npm/node_modules/playwright');
const fs=require('fs');
(async()=>{const b=await chromium.launch({headless:true}); const c=await b.newContext(); const p=await c.newPage(); await p.goto('https://www.3blue1brown.com/lessons/neural-networks',{waitUntil:'domcontentloaded'}); await p.waitForTimeout(3000);
const urls=['https://www.3blue1brown.com/assets/neural-networks-CilzC56z.js','https://www.3blue1brown.com/assets/NeuralNetwork-KdWVqtW_.js','https://www.3blue1brown.com/assets/Interactive-CdLB7QTZ.js'];
for(const u of urls){const r=await c.request.get(u); const t=await r.text(); const f=u.split('/').pop(); fs.writeFileSync('3b1b-neural-networks-zh/source/raw/'+f,t); console.log(f,r.status(),t.length,t.slice(0,300));}
await b.close();})();
