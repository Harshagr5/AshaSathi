const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const VAD=require('../frontend/dist/assets/voice-activity.js');
const settle=async()=>{for(let i=0;i<70;i++)await Promise.resolve();};
function harness(){
 const elements=new Map(),requests=[],nodes=[],audios=[],timers=new Map();let stopped=0,next=0,result={state:'awaiting_confirmation',transcript:'visit',text:'Please confirm'},hold;
 const element=()=>({value:'',listeners:{},children:[],classList:{toggle(){}},addEventListener(k,f){this.listeners[k]=f;},querySelector(){return {remove(){}};},append(...a){this.children.push(...a);},replaceChildren(){this.children=[];}});
 const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
 get('worker').value='asha-178';get('language').value='hi-IN';get('pin').value='1234';
 const track={stop(){stopped++;},addEventListener(){}};
 class AC{constructor(){this.sampleRate=16000;this.audioWorklet={addModule:async()=>{}};}async resume(){}async close(){}createMediaStreamSource(){return {connect(){},disconnect(){}};}createGain(){return {gain:{},connect(){},disconnect(){}};}}
 class Node{constructor(){this.port={};nodes.push(this);}connect(){}disconnect(){}}
 class Audio{constructor(){audios.push(this);}async play(){}pause(){}end(){this.onended?.();}}
 const response=value=>({ok:true,headers:{get:()=> 'application/json'},json:async()=>value});
 vm.runInNewContext(fs.readFileSync('frontend/dist/assets/phone.js','utf8'),{
  document:{getElementById:get,createElement:element,addEventListener(){}},window:{addEventListener(){}},
  navigator:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}},
  Audio,AudioContext:AC,AudioWorkletNode:Node,VoiceActivityDetector:VAD,Blob,FormData,URL:{createObjectURL:()=> 'blob:test',revokeObjectURL(){}},
  setTimeout:(f,ms)=>{timers.set(++next,{f,ms});return next;},clearTimeout:id=>timers.delete(id),
  fetch:async(path,options)=>{requests.push({path,options});if(path==='/sessions')return response({token:'fake',session_id:'sid'});if(path.endsWith('/audio'))return hold||response(result);if(path.endsWith('/speech'))return {ok:true,headers:{get:()=> 'audio/wav'},blob:async()=>new Blob(['wave'])};throw Error(path);},
 });
 const click=async id=>{get(id).listeners.click();await settle();};
 const feed=(seconds,amp)=>{for(let i=0;i<seconds*100;i++)nodes.at(-1).port.onmessage?.({data:Float32Array.from({length:160},(_,j)=>Math.sin(j)*amp)});};
 return {get,click,feed,requests,audios,timers,response,result:x=>result=x,hold:x=>hold=x,stopped:()=>stopped,
 async start(){await get('setup').listeners.submit({preventDefault(){}});await click('call');},
 async resume(){[...timers.values()].find(t=>t.ms===450).f();await settle();}};
}
test('simulated call listens automatically, waits through TTS, confirms then releases the microphone',async()=>{
 const h=harness();await h.start();h.feed(.5,.1);h.feed(1.4,0);await settle();
 assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,1);
 assert.equal(h.get('record-state').textContent,'Draft · not saved');
 h.feed(.5,.1);h.feed(1.4,0);await settle();
 assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,1);
 h.audios[0].end();await settle();await h.resume();h.result({state:'confirmed',text:'Saved',transcript:'सही है'});
 h.feed(.5,.1);h.feed(1.4,0);await settle();h.audios[1].end();await settle();
 assert.equal(h.get('record-state').textContent,'Confirmed & saved');assert.equal(h.stopped(),1);
 assert.equal(h.get('call-state').textContent,'Saved · call ended');
 assert.equal(h.requests.some(r=>r.path.includes('/confirm')),false,'the actual speech confirmation is handled by the backend, never a hidden button');
});
test('hanging up during a pending request never plays the returned reply or restarts listening',async()=>{
 const h=harness();await h.start();let finish;h.hold(new Promise(r=>finish=r));h.feed(.5,.1);h.feed(1.4,0);await settle();await h.click('hangup');
 finish(h.response({state:'awaiting_confirmation',text:'Check me',transcript:'visit'}));await settle();
 assert.equal(h.stopped(),1);assert.equal(h.audios.length,0);assert.equal(h.get('call-state').textContent,'Call ended');
});
test('silence ends the simulated call without an upload or a save',async()=>{
 const h=harness();await h.start();[...h.timers.values()].find(t=>t.ms===60000).f();await settle();
 assert.equal(h.stopped(),1);assert.equal(h.requests.some(r=>r.path.endsWith('/audio')),false);
});
test('another visit is opt-in and cancellation always ends the call',async()=>{
 const h=harness();h.get('continue-visits').checked=true;await h.start();
 h.result({state:'confirmed',text:'Saved',transcript:'Yes'});
 h.feed(.5,.1);h.feed(1.4,0);await settle();
 assert.equal(h.stopped(),0);
 h.audios[0].end();await settle();await h.resume();
 assert.equal(h.get('call-state').textContent,'Listening…');
 h.result({state:'cancelled',text:'Discarded',transcript:'Cancel'});
 h.feed(.5,.1);h.feed(1.4,0);await settle();h.audios[1].end();await settle();
 assert.equal(h.stopped(),1);assert.equal(h.get('continue-visits').checked,false);
});
