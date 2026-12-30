const {test}=require('node:test');
const assert=require('node:assert/strict');
const VAD=require('../frontend/dist/assets/voice-activity.js');
const frame=(amplitude=0)=>Float32Array.from({length:160},(_,i)=>Math.sin(i)*amplitude);
function feed(vad,seconds,amplitude) {
  const turns=[];
  for(let i=0;i<Math.round(seconds*100);i++){const turn=vad.push(frame(amplitude));if(turn)turns.push(turn);}
  return turns;
}
test('silence, low background noise and a short click never produce a turn',()=>{
  const vad=new VAD(16000);
  assert.equal(feed(vad,3,0).length,0);
  assert.equal(feed(vad,3,0.004).length,0);
  feed(vad,0.02,0.1);
  assert.equal(feed(vad,2,0).length,0);
});
test('a short pause keeps speech together; a full pause ends exactly one turn',()=>{
  const vad=new VAD(16000);feed(vad,1,0);
  assert.equal(feed(vad,0.5,0.1).length,0);
  assert.equal(feed(vad,0.7,0).length,0);
  feed(vad,0.5,0.1);
  const turns=feed(vad,1.4,0);
  assert.equal(turns.length,1);
  const duration=turns[0].reduce((n,c)=>n+c.length,0)/16000;
  assert.ok(duration>2.15&&duration<2.25,'pre-roll and both spoken phrases are retained');
  assert.equal(feed(vad,2,0).length,0);
});
test('continuous speech is bounded below the Prisma thirty second REST limit',()=>{
  const turns=feed(new VAD(16000),29,0.1);
  assert.equal(turns.length,1);
  assert.ok(turns[0].length*0.01<=28.01);
});
test('reset drops all previous speech and begins a clean turn',()=>{
  const vad=new VAD(16000);feed(vad,0.5,0.1);vad.reset();
  assert.equal(feed(vad,2,0).length,0);
  feed(vad,0.5,0.1);assert.equal(feed(vad,1.4,0).length,1);
});
test('a brief affirmative is accepted while a click is discarded',()=>{
  const vad=new VAD(16000);feed(vad,0.18,0.1);
  assert.equal(feed(vad,1.4,0).length,1);
  feed(vad,0.02,0.1);assert.equal(feed(vad,1.4,0).length,0);
});
test('short answers end sooner and only trailing quiet is trimmed',()=>{
  const vad=new VAD(16000);
  feed(vad,0.25,0);feed(vad,0.45,0.1);
  assert.equal(feed(vad,1,0).length,0);
  const [turn]=feed(vad,0.1,0);
  assert.ok(turn.length>=92 && turn.length<=96);
  assert.equal(turn.filter(c=>c[1]!==0).length,45);
  feed(vad,3,0.1);assert.equal(feed(vad,1.15,0).length,0);
  feed(vad,0.5,0.1);assert.equal(feed(vad,1.4,0).length,1);
});
