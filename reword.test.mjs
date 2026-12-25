import test from 'node:test';import assert from 'node:assert/strict';
import {reword,isOldSignal,run} from './reword.mjs';
const CA='3eYiarFFaGEWcScatcGeaMvnmB72Ap6mTaQCZLfjpump',btn=l=>[{type:1,components:[{type:2,style:5,label:l,url:'https://pump.fun/coin/'+CA}]}],timestamp='2026-12-24T04:11:24.173000+00:00';
// Copied from real posts of 2026-12-24.
const sell=(id='2')=>({id,webhook_id:'9',timestamp,components:btn('Sell on Pump.fun'),attachments:[{id:'1'}],embeds:[{title:'🧪 TESTING · 🔴 SELL · $SHAKEOUT · 🎓 Graduates · 🛑 Stop loss',description:'Spotted at $0.00003339 · 🟢 BUY posted 1m later · bought at $0.00004734 (+41.8% since spotted)\nSell signal at $0.00001937 · sold right after this post at $0.00001109 (-42.7% since the signal) · held 24m\n❌ Loss: **−$7.79** (-77.9% on $10, after fees)\n🎓 Graduates v2 Scoreboard: 316 finished · **43%** win rate · avg **-14.1%** per trade · total **−$445.99**'}]});
const buy=(id='1')=>({id,webhook_id:'9',timestamp,components:btn('Buy on Pump.fun'),embeds:[{title:'🧪 TESTING · 🎓 GRADUATE · $SHAKEOUT',description:'Left Pump.fun **16m ago** · Liquidity $11K · MC $37K\nLast 15m: 362 buyers · 58% buys · volume $37K\nPrice vs graduation: **+44.8%** — held up after the 5-min auto-buy\n✅ LP burned by PumpSwap\nScore **86**/100\n[DexScreener](https://dexscreener.com/solana/HFQCUyataqKdbhvQPBk8kwboG2qeMB5rN3siLbo64yAn) · [RugCheck](https://rugcheck.xyz/tokens/'+CA+')\n`'+CA+'`'},{title:'🧪 TESTING · 🟢 BUY · $SHAKEOUT · 🎓 Graduates · paper trade v2',description:'Spotted at **$0.00003339**. the 🔴 SELL post shows it.\nSell rules'}]});
test('a SELL post becomes a RESULT card and keeps the loss',()=>{
  const b=reword(sell()),t=JSON.stringify(b);
  assert.match(t,/❌ \$SHAKEOUT · RESULT −77\.9%/);assert.match(t,/−\$7\.79 on a simulated \$10, fees included/);assert.match(t,/ended: stop loss/);assert.match(t,/Price in \$0\.00004734 · price out \$0\.00001109 · held 24m/);assert.match(t,/316 finished/);
  assert.doesNotMatch(t,/BUY|SELL|Sell on|Buy on/);assert.deepEqual([b.flags,b.content,b.embeds,b.attachments,b.allowed_mentions],[32768,null,null,[],{parse:[]}]);assert.ok(t.includes(CA));
});
test('a BUY post becomes a CALLED card with the same facts',()=>{
  const t=JSON.stringify(reword(buy()));assert.match(t,/🎓 \$SHAKEOUT · CALLED/);assert.match(t,/16 min\*\* before the call · Liquidity \$11K · MC \$37K/);assert.match(t,/Score \*\*86\*\*/);assert.match(t,/HFQCUyataqKdbhvQPBk8kwboG2qeMB5rN3siLbo64yAn/);assert.doesNotMatch(t,/BUY|SELL|Buy on|auto-buy/);
});
test('the older cue post becomes a RESULT card with its price move',()=>{
  const m=sell('4');m.embeds[0].description='Sell signal at **$0.00000106** (-97.6% since the buy at $0.00004401). Selling the $10 paper trade at the price right after this post…\nIf you bought this coin from the 🟢 BUY alert, this is your cue: the button opens it on Pump.fun so you can sell.';
  const t=JSON.stringify(reword(m));assert.match(t,/❌ \$SHAKEOUT · RESULT −97\.6%/);assert.match(t,/Price in \$0\.00004401 · price at the end \$0\.00000106/);assert.match(t,/before fees/);assert.doesNotMatch(t,/BUY|SELL|cue|you can sell/);
});
test('anything else is left alone',()=>{
  assert.equal(isOldSignal({...sell(),webhook_id:undefined}),false);assert.equal(reword({id:'3',webhook_id:'9',timestamp,embeds:[{title:'📊 🎓 Graduates paper scoreboard'}]}),null);
  const odd=sell();odd.embeds[0].description='no numbers here';assert.equal(reword(odd),null);
  assert.equal(isOldSignal({webhook_id:'9',components:[{type:17,components:[]}],embeds:[]}),false);
});
test('run: edits up to the limit, only GET and PATCH, stops when the webhook is wrong',async()=>{
  const id=n=>'15855144068827095'+String(10+n),db=Object.fromEntries([0,1,2,3].map(n=>[id(n),n%2?buy(id(n)):sell(id(n))])),calls=[];let limited=true;
  const get=async(u,o={})=>{const k=u.match(/messages\/(\d+)/)[1];calls.push(o.method||'GET');if(limited){limited=false;return {status:429,ok:false,json:async()=>({retry_after:.1})};}
    if(!db[k])return {status:404,ok:false};if(o.method==='PATCH')db[k]={...db[k],...JSON.parse(o.body)};return {status:200,ok:true,json:async()=>db[k],text:async()=>''};};
  const go=max=>run({hook:'https://x',ids:Object.keys(db),max,get,sleep:async()=>{},log(){}});
  assert.equal((await go(2)).edited,2);const r=await go(99);assert.deepEqual([r.edited,r.already],[2,2]);assert.ok(calls.every(c=>c==='GET'||c==='PATCH'));
  await assert.rejects(run({hook:'https://x',ids:[20,21,22,23,24,25].map(id),max:9,get,sleep:async()=>{},log(){}}),/not from this webhook/);
});
