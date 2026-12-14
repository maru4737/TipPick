const test=require('node:test');
const assert=require('node:assert/strict');
const ui=require('../src/control/dashboard.js');
test('operational diagnosis does not pretend to modify code or await release',()=>{
 const v=ui.commandView({id:'ops',state:'COMPLETED',plan:{intent:'operations'},result:{summary:'실제 중단 기록 확인'}},null,[]);
 assert.deepEqual(v.stages.map(s=>s.label),['업무 접수','실제 작업 기록 확인']);
 assert.equal(v.completed,2);
 assert.equal(v.outcome,'실제 중단 기록 확인');
});
test('development flow never invents independent QA or deployment',()=>{
 const stages=ui.developmentStages({id:'x',state:'REVIEW_REQUIRED'},[{command_id:'x',status:'SUCCEEDED'}]);
 assert.equal(stages.find(s=>s.team==='development').state,'SUCCEEDED');
 assert.equal(stages.find(s=>s.team==='review').state,'REVIEW_REQUIRED');
 assert.equal(stages.find(s=>s.team==='release').state,'PENDING');
});
test('development waiting has no animated fake progress',()=>{
 const v=ui.commandView({id:'x',text:'UI 수정',state:'WAITING_FOR_RUNNER'},null,[]);
 assert.equal(v.stages.filter(s=>s.state==='RUNNING').length,0);
 assert.equal(v.kind,'waiting');
});
test('blog navigation preserves domain and supports local services',()=>{
  assert.equal(ui.blogHref('https://samsamoo.com/control/'),'https://samsamoo.com/blog/');
  assert.equal(ui.blogHref('http://127.0.0.1:8731/'),'http://127.0.0.1:8732/blog/');
});
test('unknown usage is a problem, never completion',()=>{
 const v=ui.commandView({id:'x',text:'글 작성',state:'BLOCKED',result:{reason:'worker exit 1; receipt UNKNOWN; no automatic retry'}},null,[]);
 assert.equal(v.kind,'problem');assert.match(v.issue,/사용량/);assert.doesNotMatch(v.issue,/UNKNOWN|receipt|exit/);
 assert.match(v.next,/확인/);
});
test('ten-team success explicitly remains unpublished',()=>{
 const c={id:'x',text:'글 작성',state:'SUCCEEDED',result:{publication:'DRAFT_ONLY'}};
 const run={article_id:'a',steps:Object.keys(ui.TEAMS).map((team,i)=>({team,step:team,state:'SUCCEEDED',updated_at:String(i).padStart(2,'0'),result:{summary:'완료'}}))};
 const v=ui.commandView(c,run,[]);assert.equal(v.completed,10);assert.match(v.outcome,/초안/);assert.match(v.outcome,/공개되지/);
});
test('published content is shown as public',()=>{
 const v=ui.commandView({id:'x',state:'SUCCEEDED',result:{publication:'PUBLISHED'}},{article_id:'a',draft:{title:'공개 글'},steps:[]},[]);
 assert.equal(v.published,true);assert.match(v.stage,/공개 발행 완료/);assert.match(v.outcome,/공개/);
});
test('recheck supersedes failed gate but original evidence remains',()=>{
 const run={steps:[{team:'qa-security',step:'qa-security',state:'BLOCKED',updated_at:'1',result:{summary:'수정 필요'}},{team:'qa-security',step:'qa-security-recheck',state:'SUCCEEDED',updated_at:'2',result:{summary:'재검수 통과'}},{team:'design',step:'design',state:'RUNNING',updated_at:'3'}]};
 const v=ui.commandView({id:'x',state:'RUNNING',result:{team:'design'}},run,[]);
 assert.equal(v.completed,1);assert.match(v.stage,/디자인/);assert.equal(v.history.length,3);
 assert.equal(v.stages.filter(s=>s.state==='RUNNING').length,1);
});
test('JSON team messages become plain summary and markup is escaped',()=>{
 assert.equal(ui.humanText('{"verdict":"PASS","summary":"수정 후 검수를 통과했어요","findings":[]}'),'수정 후 검수를 통과했어요');
 assert.doesNotMatch(ui.escapeHtml('<img onerror="x">'),/<img/);
 assert.equal(ui.humanText('{"opaque":"internal"}'),'상세 설명이 아직 기록되지 않았어요.');
});
test('legacy official-only block explains the new reference discovery policy',()=>{
 assert.match(ui.humanText('이 주제의 공식 출처가 아직 등록되지 않았습니다. 임의로 다른 주제의 글을 만들지 않습니다.'),/검색·사용자 경험형 참고 자료/);
});
test('generic failure uses actual task evidence',()=>{
 const v=ui.commandView({id:'x',state:'BLOCKED',result:{}},null,[{command_id:'x',status:'BLOCKED',updated_at:'1',evidence_json:JSON.stringify({summary:'bwrap: Operation not permitted'})}]);
 assert.match(v.issue,/격리/);assert.equal(v.kind,'problem');
});
test('nested sandbox failure explains the service-context cause',()=>{
 const v=ui.commandView({id:'x',state:'BLOCKED',result:{reason:'bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted'}},null,[]);
 assert.match(v.issue,/제한된 실행 셸/);assert.match(v.issue,/호스트 실행 서비스/);
});
test('receipt status without a reason still explains the failure',()=>{
 const v=ui.commandView({id:'x',state:'FAILED',result:{receiptStatus:'UNKNOWN'}},null,[]);
 assert.match(v.issue,/결과와 사용량/);
});
test('long instructions are summarized without losing the original',()=>{
 const original='공식 문서 https://docs.python.org/3/ 를 참고해 '+ '글 작성을 부탁해요. '.repeat(30);
 const v=ui.commandView({id:'x',text:original,state:'RECEIVED'},null,[]);
 assert.ok(v.title.length<=100);assert.equal(v.instruction,original);assert.doesNotMatch(v.title,/https:/);
});
test('interrupted invocation is uncertain but a confirmed rejected review is not',()=>{
 assert.equal(ui.hasUncertainCalls([{state:'BLOCKED',steps:[{state:'UNKNOWN_RECEIPT',receipt:null}]}]),true);
 assert.equal(ui.hasUncertainCalls([{state:'BLOCKED',steps:[{state:'BLOCKED',receipt:{input_tokens:1,output_tokens:2}}]}]),false);
});
test('HTTP browsers without randomUUID can still submit idempotent commands',()=>{
 const random={getRandomValues:array=>{array.fill(7);return array}};
 assert.equal(ui.newRequestKey(random),'07'.repeat(16));
 assert.equal(ui.newRequestKey({randomUUID:()=> 'secure-uuid'}),'secure-uuid');
});
