const https = require('https');
const qs = require('querystring');
async function translate(text){
  const params = qs.stringify({client:'dict-chrome-ex', sl:'en', tl:'zh-CN', q:text});
  return new Promise((resolve,reject)=>{
    https.get('https://clients5.google.com/translate_a/t?'+params, res=>{let b='';res.on('data',d=>b+=d);res.on('end',()=>resolve([res.statusCode,b.slice(0,2000)]));}).on('error',reject);
  });
}
(async()=>{
 const text = `Right now, when I say neuron, all I want you to think is "a thing that holds a number." Specifically, a number between 0.0 and 1.0. Neural networks are really just a bunch of neurons connected together. This number inside the neuron is called the "activation" of that neuron, and the image you might have in your mind is that each neuron is lit up when its activation is a high number.`;
 console.log(await translate(text));
})();
