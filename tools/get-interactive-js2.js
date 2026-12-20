const { chromium } = require('C:/Users/jax/AppData/Roaming/npm/node_modules/playwright');
const fs=require('fs');
(async()=>{const b=await chromium.launch({headless:true}); const p=await b.newPage(); await p.goto('https://www.3blue1brown.com/lessons/neural-networks',{waitUntil:'domcontentloaded'}); await p.waitForTimeout(3000);
for(const f of ['NeuralNetwork-KdWVqtW_.js','Interactive-CdLB7QTZ.js']){const t=await p.evaluate(async(f)=>{const r=await fetch('/assets/'+f);return await r.text();},f); fs.writeFileSync('3b1b-neural-networks-zh/source/raw/'+f,t); console.log(f,t.length);}
await b.close();})();
