const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
test('walkthrough keeps all three cases independent and only queues a confirmed concern',()=>{
 const html=fs.readFileSync('frontend/dist/demo.html','utf8');
 const elements={};const get=id=>elements[id]??={};
 const document={querySelectorAll:()=>[],querySelector:get,getElementById:get,addEventListener(){}};
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document});
 const act=action=>get('turn').onclick({target:{dataset:{action}}});
 const record=()=>get('record').innerHTML;
 const clips=new Set();
 function check(){for(const match of get('turn').innerHTML.matchAll(/src="(assets[^"]+)"/g))clips.add(match[1])}
 check();act('draft');check();assert.doesNotMatch(record(),/1 · Aarush/);
 act('discard');assert.doesNotMatch(record(),/1 · Aarush/);
 act('restart');act('draft');act('confirm');assert.match(record(),/1 · Aarush/);
 act('review');assert.doesNotMatch(record(),/1 · Aarush/);
 get('reset').onclick();act('draft');act('confirm');act('follow');assert.match(record(),/Follow-up needed/);
 for(const name of ['Reena','Kavya']){
   act('next');check();assert.match(record(),new RegExp(name));act('draft');check();act('confirm');assert.doesNotMatch(record(),/1 · Aarush/);
 }
 assert.equal(clips.size,12);
});
