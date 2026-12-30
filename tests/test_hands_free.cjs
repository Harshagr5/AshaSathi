/* Exercise the actual browser controller with synthetic PCM and fake API/audio. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const VAD=require('../frontend/dist/assets/voice-activity.js');
const settle=async()=>{for(let i=0;i<50;i++)await Promise.resolve();};
function harness({savedWorker=null,savedDraft=null,savedConversation=[],expired=false,portal='asha',savedAnm=null,rejectLogin=false,networkWorkers=null,networkOverview=null,workerRecords=null}={}) {
  const elements=new Map(),requests=[],audios=[],nodes=[],timers=new Map();let nextTimer=0,stopped=0;
  const memory=new Map(savedWorker?[['asha-worker',JSON.stringify(savedWorker)]]:[]);
  if(savedAnm)memory.set('asha-anm',JSON.stringify(savedAnm));
  const element=()=>({value:'',hidden:false,disabled:false,dataset:{},classList:{toggle(){}},listeners:{},children:[],
    addEventListener(type,fn){this.listeners[type]=fn;},querySelector(){return {innerHTML:'',remove(){}};},
    append(...items){this.children.push(...items);},showModal(){this.open=true;},close(){this.open=false;},setAttribute(k,v){this[k]=v;},focus(){}});
  const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const document={body:{dataset:{portal}},getElementById:get,querySelectorAll:()=>[],querySelector:()=>element(),createElement:element,addEventListener(){}};
  const track={stop(){stopped++;},addEventListener(){}};
  class AudioContext {constructor(){this.sampleRate=16000;this.destination={};this.audioWorklet={addModule:async()=>{}};}async resume(){}async close(){}createMediaStreamSource(){return {connect(){},disconnect(){}};}createGain(){return {gain:{},connect(){},disconnect(){}};}}
  class AudioWorkletNode {constructor(){this.port={};nodes.push(this);}connect(){}disconnect(){}}
  class Audio {constructor(){this.listeners={};audios.push(this);}async play(){}pause(){}addEventListener(k,f){this.listeners[k]=f;}removeEventListener(k){delete this.listeners[k];}end(){this.listeners.ended?.();}}
  const response=result=>({ok:true,headers:{get:()=> 'application/json'},json:async()=>result});
  let result={state:'answer',text:'आज की विजिट',transcript:'आज किसके घर जाना है?'};
  let hold=null;
  const context={document,window:{location:{hash:'#voice'},addEventListener(){},AudioWorkletNode},navigator:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}},
    Audio,AudioContext,AudioWorkletNode,VoiceActivityDetector:VAD,Blob,FormData,URL:{createObjectURL:()=> 'blob:test',revokeObjectURL(){}},Intl,Date,Float32Array,ArrayBuffer,DataView,Set,Promise,
    sessionStorage:{getItem:k=>memory.get(k)||null,setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k)},setTimeout:(fn,ms)=>{timers.set(++nextTimer,{fn,ms});return nextTimer;},clearTimeout:id=>timers.delete(id),
    fetch:async(path,options)=>{requests.push({path,options});
      if(path==='/health')return response({today:'2026-10-20'});
      if(path==='/demo/workers')return response(networkWorkers||[{id:'asha-01',name:'Savita',village:'Demo Khedgaon'}]);
      if(path==='/examples')return response({examples:{}});
      if(path==='/sessions')return rejectLogin?{ok:false,status:401,json:async()=>({detail:'Invalid worker ID or PIN.'})}:response({session_id:'test',token:'fake'});
      if(path.endsWith('/draft'))return expired?{ok:false,status:401,json:async()=>({detail:'Expired session'})}:response(savedDraft);
      if(path.endsWith('/conversation'))return response(savedConversation);
      if(path.endsWith('/records'))return response(workerRecords||{worker:{id:'asha-01',name:'Savita',village:'Demo Khedgaon'},patients:[],tasks:[],visits:[],flags:[]});
      if(path.startsWith('/anm/')&&path.endsWith('/overview'))return response(networkOverview||{patients:[],tasks:[],visits:[],flags:[]});
      if(path.endsWith('/audio')){if(hold)return hold;return response(result);}
      if(path.endsWith('/speech'))return {ok:true,headers:{get:()=> 'audio/wav'},blob:async()=>new Blob(['fake'])};
      throw Error('Unexpected '+path);
    }};
  vm.runInNewContext(fs.readFileSync('frontend/dist/assets/app.js','utf8'),context);
  const click=async id=>{get(id).listeners.click();await settle();};
  const feed=(seconds,amplitude)=>{const node=nodes.at(-1);for(let i=0;i<seconds*100;i++)node.port.onmessage?.({data:Float32Array.from({length:160},(_,j)=>Math.sin(j)*amplitude)});};
  return {get,requests,audios,timers,memory,feed,click,stopped:()=>stopped,
    result:value=>result=value,hold:value=>hold=value,response,
    async start(){await settle();get('worker-login-id').value='asha-01';get('worker-login-language').value='hi-IN';get('worker-login-pin').value='1234';await get('worker-login-form').listeners.submit({preventDefault(){}});await settle();await click('hands-free');},
    async resume(){const timer=[...timers.values()].find(t=>t.ms===450);assert.ok(timer,'resume scheduled after playback');timer.fn();await settle();}};
}
test('spoken turns send automatically, microphone ignores TTS, confirmation saves then ends',async()=>{
  const h=harness();await h.start();assert.equal(h.get('hands-free-label').textContent,'End conversation');
  h.feed(2,0);assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,0);
  h.feed(0.5,0.1);h.feed(1.4,0);await settle();
  assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,1);
  assert.equal(h.audios.length,1);assert.equal(h.get('hands-free').disabled,false);
  h.feed(0.8,0.1);h.feed(2,0);await settle();
  assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,1,'assistant audio is never sent back');
  h.audios[0].end();await settle();await h.resume();
  h.result({state:'confirmed',text:'पुष्टि हुई और सेव किया।',transcript:'सही है'});
  h.feed(0.5,0.1);h.feed(1.4,0);await settle();
  assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,2);
  h.audios[1].end();await settle();
  assert.equal(h.get('hands-free-label').textContent,'Start hands-free');assert.equal(h.stopped(),1);
});
test('ending during an in-flight turn releases microphone and never restarts or speaks',async()=>{
  const h=harness();await h.start();let finish;h.hold(new Promise(resolve=>finish=resolve));
  h.feed(0.5,0.1);h.feed(1.4,0);await settle();await h.click('hands-free');
  assert.equal(h.stopped(),1);
  finish(h.response({state:'answer',text:'Reply',transcript:'Question'}));await settle();
  assert.equal(h.audios.length,0);assert.equal(h.get('hands-free-label').textContent,'Start hands-free');
  assert.equal([...h.timers.values()].some(t=>t.ms===450),false);
});
test('ending during playback cancels the playback wait and frees the controls',async()=>{
  const h=harness();await h.start();h.feed(0.5,0.1);h.feed(1.4,0);await settle();
  await h.click('hands-free');assert.equal(h.stopped(),1);
  assert.equal(h.get('record').disabled,false);assert.equal(h.get('send-turn').disabled,false);
  assert.equal([...h.timers.values()].some(t=>t.ms===450),false);
});
test('failed audio playback pauses hands-free instead of listening over a silent reply',async()=>{
  const h=harness();await h.start();h.feed(0.5,0.1);h.feed(1.4,0);await settle();
  h.audios[0].listeners.error();await settle();
  assert.equal(h.stopped(),1);assert.equal(h.get('record').disabled,false);
  assert.equal([...h.timers.values()].some(t=>t.ms===450),false);
});
test('an idle conversation releases the microphone without sending silence',async()=>{
  const h=harness();await h.start();
  [...h.timers.values()].find(t=>t.ms===60000).fn();await settle();
  assert.equal(h.stopped(),1);assert.equal(h.get('hands-free-label').textContent,'Start hands-free');
  assert.equal(h.requests.filter(r=>r.path.endsWith('/audio')).length,0);
});
test('refresh restores the existing draft and revision with microphone off and no new session or save',async()=>{
  const worker={worker_id:'asha-01',session_id:'previous',token:'fake',language:'hi-IN'};
  const h=harness({savedWorker:worker,savedDraft:{id:'draft-kamla',revision:3,transcript:'कमला का बच्चा दूध नहीं पी रहा',payload:{intent:'report',patient_id:'p-02',visit:{visit_date:'2026-10-20',observations:'बच्चा दूध नहीं पी रहा',flags:[]}}}});
  await settle();
  assert.equal(h.get('draft-panel').hidden,false);
  assert.equal(h.get('voice-state').textContent,'Unfinished report · not saved');
  assert.equal(h.get('session-badge').textContent,'Session restored');
  assert.equal(h.requests.some(r=>r.path==='/sessions'||r.path.includes('/confirm')||r.path.endsWith('/audio')),false);
  assert.equal(h.get('hands-free-label').textContent,'Start hands-free');
});
test('expired worker sessions are cleared without restoring a draft or starting a microphone',async()=>{
  const h=harness({savedWorker:{worker_id:'asha-01',session_id:'expired',token:'fake',language:'hi-IN'},expired:true});await settle();
  assert.equal(h.memory.has('asha-worker'),false);assert.equal(h.get('hands-free').disabled,true);
});
test('refresh displays the saved conversation instead of an empty chat',async()=>{
  const h=harness({savedWorker:{worker_id:'asha-01',session_id:'previous',token:'fake',language:'hi-IN'},savedConversation:[
    {role:'user',text:'आज की विजिट बताओ',state:null},
    {role:'assistant',text:'आज रीना के घर जाना है।',state:'answer'},
  ]});await settle();
  assert.equal(h.get('conversation').children.length,2);
  assert.equal(h.get('conversation').children[0].children[1].textContent,'आज की विजिट बताओ');
  assert.equal(h.get('conversation').children[1].children[1].textContent,'आज रीना के घर जाना है।');
  assert.equal(h.get('hands-free-label').textContent,'Start hands-free');
});
test('a new-patient clarification speaks and resumes listening without ending the conversation',async()=>{
  const h=harness();await h.start();
  h.result({state:'clarification',text:'घर का नंबर क्या है?',transcript:'नया मरीज दिव्य है।'});
  h.feed(0.5,0.1);h.feed(1.4,0);await settle();h.audios[0].end();await settle();await h.resume();
  assert.equal(h.get('hands-free-label').textContent,'End conversation');
  assert.equal(h.get('voice-state').textContent,'Listening · pause to send');
  assert.equal(h.stopped(),0);
});
test('no-speech retry adds no empty user message and resumes hands-free after the reply',async()=>{
  const h=harness();await h.start();
  h.result({state:'clarification',text:'आवाज़ साफ़ नहीं सुनाई दी। कृपया दोबारा बोलें।',transcript:'',speech_issue:'no_speech'});
  h.feed(0.5,0.1);h.feed(1.4,0);await settle();
  assert.equal(h.get('conversation').children.filter(x=>x.className==='chat-message user').length,0);
  assert.equal(h.audios.length,1);
  h.audios[0].end();await settle();await h.resume();
  assert.equal(h.get('hands-free-label').textContent,'End conversation');
  assert.equal(h.stopped(),0);
});
test('ASHA portal ignores an ANM session and requests only worker-scoped records',async()=>{
  const h=harness({savedWorker:{worker_id:'asha-01',session_id:'own',token:'fake',language:'hi-IN'},savedAnm:{session_id:'anm',token:'admin'}});await settle();
  assert.ok(h.requests.some(r=>r.path==='/sessions/own/records'));
  assert.equal(h.requests.some(r=>r.path.startsWith('/anm/')),false);
  assert.equal(h.get('account-label').textContent,'Savita');
});
test('ANM portal ignores worker session data',async()=>{
  const h=harness({portal:'anm',savedWorker:{worker_id:'asha-01',session_id:'own',token:'fake',language:'hi-IN'}});await settle();
  assert.equal(h.requests.some(r=>r.path.startsWith('/sessions/')),false);
  assert.equal(h.get('login-dialog').open,true);
});
test('worker sign-out clears the visible area, token and microphone',async()=>{
  const h=harness();await h.start();await h.click('worker-signout');
  assert.equal(h.memory.has('asha-worker'),false);assert.equal(h.get('main').hidden,true);
  assert.equal(h.get('worker-login-dialog').open,true);assert.equal(h.stopped(),1);
  assert.equal(h.get('hands-free').disabled,true);
});
test('a bad PIN does not open the ASHA area or fetch records',async()=>{
  const h=harness({rejectLogin:true});await settle();
  h.get('worker-login-id').value='asha-01';h.get('worker-login-language').value='hi-IN';
  await h.get('worker-login-form').listeners.submit({preventDefault(){}});await settle();
  assert.equal(h.get('worker-login-dialog').open,true);assert.equal(h.get('main').hidden,true);
  assert.equal(h.requests.some(r=>r.path.endsWith('/records')),false);
  assert.equal(h.get('worker-login-error').textContent,'Invalid worker ID or PIN.');
});
test('large community lists paginate, filter care groups and keep village totals consistent',async()=>{
  const villages=['Demo Khedgaon','Demo Rampur','Demo Sonapur','Demo Ambapara'];
  const workers=Array.from({length:180},(_,i)=>({id:'w'+i,name:'Worker '+i,village:villages[i%4]}));
  const patients=Array.from({length:120},(_,i)=>({id:'person-'+i,name:'Person '+i,worker_id:'w'+i,household:String(i),category:i%2?'child':'pregnancy',life_stage:i%2?'infant':'pregnancy',birth_date:i%2?'2026-07-20':'1998-01-01',gestational_weeks:i%2?null:24}));
  const h=harness({portal:'anm',savedAnm:{session_id:'anm-test',token:'fake'},networkWorkers:workers,networkOverview:{patients,tasks:[],flags:[],visits:[]}});
  await settle();
  assert.equal(h.get('coverage-label').textContent,'180 ASHA workers · 4 villages · 120 people');
  assert.equal((h.get('people-body').innerHTML.match(/data-patient=/g)||[]).length,50);
  assert.match(h.get('people-body').innerHTML,/Pregnant woman · 24 weeks at registration/);
  assert.match(h.get('people-body').innerHTML,/Infant · 3 months/);
  await h.click('people-next');
  assert.equal(h.get('people-range').textContent,'Showing 51–100 of 120 people');
  h.get('care-group-filter').value='infant';h.get('care-group-filter').listeners.change();
  assert.equal(h.get('people-count').textContent,60);
  assert.equal(h.get('people-range').textContent,'Showing 1–50 of 60 people');
  assert.equal(h.get('people-prev').disabled,true);
  h.get('people-search').value='Person 119';h.get('people-search').listeners.input();
  assert.equal(h.get('people-count').textContent,1);
  assert.equal(h.get('people-next').disabled,true);
  h.get('people-search').value='';h.get('village-filter').value='Demo Rampur';h.get('village-filter').listeners.change();
  assert.equal(h.get('coverage-label').textContent,'45 ASHA workers · 1 village · 30 people');
  assert.equal(h.get('people-count').textContent,30);
  assert.ok(!h.get('worker-filter').innerHTML.includes('Worker 0</option>'));
});
test('measurement draft compares only the matched person with their latest recorded measurements',async()=>{
 const person={id:'p-01',worker_id:'asha-01',name:'Reena',names:['Reena','रीना','રીના'],household:'8',category:'pregnancy'};
 const h=harness({workerRecords:{worker:{id:'asha-01',name:'Hema',village:'Demo Ramgarh'},patients:[person],tasks:[],flags:[],visits:[
  {patient_id:'other-person',created:99,payload:{visit_date:'2026-10-29',bp_systolic:190,bp_diastolic:120,weight_kg:80}},
  {patient_id:'p-01',created:5,payload:{visit_date:'2026-10-27',bp_systolic:120,bp_diastolic:80,weight_kg:58}},
  {patient_id:'p-01',created:1,payload:{visit_date:'2026-10-20',bp_systolic:122,bp_diastolic:82,weight_kg:57}},
 ]}});
 await h.start();h.result({state:'awaiting_confirmation',text:'Please check',transcript:'BP 118/78, weight 59',proposed:{patient_id:'p-01',visit:{visit_date:'2026-11-03',observations:'No new concern',bp_systolic:118,bp_diastolic:78,weight_kg:59,flags:[]}}});
 h.feed(.5,.1);h.feed(1.4,0);await settle();
 const view=h.get('draft-content').innerHTML;
 assert.match(view,/120\/80/);assert.match(view,/58 kg/);assert.match(view,/118\/78/);assert.match(view,/59 kg/);
 assert.doesNotMatch(view,/190\/120|122\/82/);
 assert.equal(h.requests.some(r=>r.path.includes('/confirm')),false);
});

test('guided collection keeps listening and disables confirmation until the readback',async()=>{
  const h=harness();await h.start();
  const proposed={intent:'report',patient_id:'p-01',visit:{visit_date:'2026-10-20',observations:'',flags:[]}};
  h.result({state:'collecting',text:'बीपी कितना था?',transcript:'रीना की विजिट शुरू करें',draft_id:'guided',revision:1,proposed});
  h.feed(.5,.1);h.feed(1.4,0);await settle();
  assert.equal(h.get('confirm-draft').disabled,true);
  assert.equal(h.get('draft-panel').hidden,false);
  assert.equal(h.get('voice-caption').textContent,'बीपी कितना था?');
  h.audios[0].end();await settle();await h.resume();
  assert.equal(h.get('hands-free-label').textContent,'End conversation');
  h.result({state:'awaiting_confirmation',text:'Please confirm',transcript:'120/80',draft_id:'guided',revision:2,proposed});
  h.feed(.5,.1);h.feed(1.4,0);await settle();
  h.audios[1].end();await settle();
  await h.click('hands-free');
  assert.equal(h.get('confirm-draft').disabled,false);
});

test('refresh restores the collection question and keeps confirmation disabled',async()=>{
  const h=harness({savedWorker:{worker_id:'asha-01',session_id:'previous',token:'fake',language:'hi-IN'},
    savedDraft:{id:'guided',revision:2,stage:'collecting',asked_field:'weight_kg',prompt:'वजन कितना था?',
      payload:{intent:'report',patient_id:'p-01',visit:{visit_date:'2026-10-20',observations:'No concerns',flags:[]}}}});
  await settle();
  assert.equal(h.get('confirm-draft').disabled,true);
  assert.equal(h.get('voice-caption').textContent,'वजन कितना था?');
  assert.equal(h.get('draft-status').textContent,'In progress · unsaved');
  assert.match(h.get('draft-content').innerHTML, /Weight in kg/);
  assert.equal(h.requests.some(r=>r.path.includes('/confirm')),false);
});

test('ANM ranks repeat reports and counts distinct people across weekly windows',async()=>{
  const workers=[{id:'w',name:'Hema',village:'Ramgarh'}];
  const patients=['A','B'].map(id=>({id,worker_id:'w',name:id,household:id,category:'pregnancy'}));
  const report=(id,patient_id,visit_date,status='pending')=>({
    id,visit_id:id,worker_id:'w',patient_id,visit_date,status,visit_type:'anc',
    name:patient_id,village:'Ramgarh',household:patient_id,reason:'Concern',evidence_quote:'Reported'
  });
  const flags=[report('1','A','2026-10-20'),report('2','B','2026-10-20'),
    report('3','B','2026-10-19','follow_up'),report('4','B','2026-10-13','reviewed')];
  const h=harness({portal:'anm',savedAnm:{session_id:'anm-test',token:'fake'},networkWorkers:workers,
    networkOverview:{patients,tasks:[],flags,visits:[]}});
  await settle();
  assert.match(h.get('signals').innerHTML,/1 → 2/);
  const list=h.get('concerns').innerHTML;
  assert.ok(list.indexOf('data-review="2"')<list.indexOf('data-review="1"'));
  assert.match(list,/2 open visits/);
  assert.doesNotMatch(list,/data-review="4"/);
});

test('a serious first report precedes repeat overdue visits and older serious reports',async()=>{
  const workers=[{id:'w',name:'Hema',village:'Ramgarh'}];
  const patients=['Old','New','Earlier'].map(id=>({id,worker_id:'w',name:id,household:id,category:'other'}));
  const flags=['Old','Old','Earlier','New'].map((name,i)=>({
    id:String(i),visit_id:String(i),worker_id:'w',patient_id:name,name,
    household:name,village:'Ramgarh',visit_type:'other',visit_date:i===3?'2026-10-20':'2026-10-12',
    status:'pending',reported_at:100+i,priority_reason:i>=2?'Worsening reported':null,
    reason:'Concern',evidence_quote:'Reported'
  }));
  const tasks=[{patient_id:'Old',worker_id:'w',status:'pending',due_date:'2026-10-09',reason:'Visit'}];
  const h=harness({portal:'anm',savedAnm:{session_id:'anm-test',token:'fake'},networkWorkers:workers,
    networkOverview:{patients,tasks,flags,visits:[]}});
  await settle();
  assert.deepEqual([...h.get('concerns').innerHTML.matchAll(/data-review="(\d+)"/g)].map(m=>m[1]),['3','2','0','1']);
  assert.match(h.get('signals').innerHTML,/Review first · 2/);
});
test('ASHA can opt in to a second visit after the saved reply finishes',async()=>{
 const h=harness();h.get('continue-visits').checked=true;await h.start();
 h.result({state:'confirmed',text:'Saved',transcript:'Yes'});
 h.feed(.5,.1);h.feed(1.4,0);await settle();h.audios[0].end();await settle();await h.resume();
 assert.equal(h.stopped(),0);await h.click('hands-free');assert.equal(h.stopped(),1);
 assert.equal(h.get('continue-visits').checked,false);
});
