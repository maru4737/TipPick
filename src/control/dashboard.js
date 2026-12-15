'use strict';
const TEAMS={'pm':'PM 총괄','architecture':'설계','research':'자료 조사','content':'글 작성','qa-security':'독립 검수','development':'코드 검토','design':'디자인','image-qa':'이미지 필요성 검토','infrastructure':'운영 확인','publishing-analytics':'발행 준비'};
const MESSAGE_TYPES={'REQUEST':'팀 요청','QUESTION':'질문','ANSWER':'팀 답변','PROPOSAL':'제안','REVIEW':'검토 결과','FIX_REQUEST':'수정 요청','DECISION':'결정','HANDOFF':'자동 전달','STATUS':'상태','BLOCKER':'중단 기록','RESULT':'팀 결과'};
const STATES={RECEIVED:'접수됨',QUEUED:'순서 대기',PLANNING:'처리 방법 검토 중',READY:'시작 준비',RUNNING:'진행 중',VERIFYING:'결과 확인 중',SUCCEEDED:'완료',COMPLETED:'완료',BLOCKED:'확인 필요',FAILED:'처리 실패',CANCELLED:'취소됨',PAUSED:'일시정지',WAITING_APPROVAL:'승인 대기',WAITING_FOR_RUNNER:'실행기 연결 대기',WAITING_FOR_QUOTA:'사용량 창구 대기',PENDING:'대기',IDLE:'대기',UNKNOWN_RECEIPT:'실행 결과 확인 필요'};
const ACTIVE=new Set(['RECEIVED','QUEUED','PLANNING','READY','RUNNING','VERIFYING']);
const DONE=new Set(['SUCCEEDED','COMPLETED']);
STATES.REVIEW_REQUIRED='수정본 검수·반영 대기';
STATES.TIMEOUT='응답 시간 초과';
function developmentStages(c,tasks){
 if(c.plan?.intent==='operations')return [{team:'intake',label:'업무 접수',state:'SUCCEEDED'},{team:'operations',label:'실제 작업 기록 확인',state:DONE.has(c.state)?'SUCCEEDED':c.state}];
 if(c.plan?.intent==='read_only')return [{team:'intake',label:'업무 접수',state:'SUCCEEDED'},{team:'development',label:'조회·설명',state:DONE.has(c.state)?'SUCCEEDED':c.state}];
 const task=tasks.filter(t=>t.command_id===c.id).at(-1);
 const started=c.state==='RUNNING'||Boolean(task&&task.status!=='WAITING_FOR_RUNNER');
 const finished=['REVIEW_REQUIRED','COMPLETED','SUCCEEDED'].includes(c.state);
 return [
  {team:'intake',label:'업무 접수',state:'SUCCEEDED',summary:'요청을 저장하고 업무 ID를 부여했어요.'},
  {team:'plan',label:'업무 분류·배정',state:started||finished?'SUCCEEDED':c.state==='PLANNING'?'RUNNING':'PENDING'},
  {team:'development',label:c.plan?.intent==='read_only'?'조회·설명':'코드 수정·테스트',state:finished?'SUCCEEDED':started?c.state:'PENDING'},
  {team:'review',label:'독립 검수',state:c.state==='REVIEW_REQUIRED'?'REVIEW_REQUIRED':'PENDING'},
  {team:'release',label:'운영 반영',state:'PENDING'}
 ];
}
const hasUncertainCalls=runs=>runs.some(run=>run.steps.some(step=>!step.receipt&&['BLOCKED','UNKNOWN_RECEIPT'].includes(step.state)||!step.receipt&&step.state==='RUNNING'&&run.state!=='RUNNING'));
const escapeHtml=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
function blogHref(origin){const u=new URL('/blog/',origin);if(['127.0.0.1','localhost','[::1]'].includes(u.hostname)&&u.port==='8731')u.port='8732';return u.href;}
function newRequestKey(random){return random.randomUUID?random.randomUUID():Array.from(random.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');}
function humanText(value,fallback='상세 설명이 아직 기록되지 않았어요.'){
 if(!value)return fallback;
 if(typeof value==='object')return humanText(value.summary||value.reason||value.error,fallback);
 let text=String(value).trim();
 if(/^[{\[]/.test(text)){try{return humanText(JSON.parse(text),fallback)}catch{return fallback}}
 const messages=[
 [/UNKNOWN|unknown receipt|unreconciled|receipt missing|usage missing/i,'이전 AI 호출의 결과와 사용량을 확인하지 못했어요. 중복 실행을 막기 위해 보류했어요.'],
 [/RTM_NEWADDR|NETLINK_ROUTE|bwrap: loopback/i,'Control.Web가 제한된 실행 셸 안에서 시작되어 격리 실행을 만들지 못했어요. 호스트 실행 서비스로 재기동하면 새 작업부터 다시 실행할 수 있어요.'],
 [/bwrap|bubblewrap|Operation not permitted|sandbox/i,'코드 실행을 위한 격리 환경에서 권한 오류가 발생했어요. 실행 환경을 복구해야 해요.'],
 [/repair cap|invocation cap|limit reached|quota|rate.?limit/i,'정해진 사용량 또는 재시도 한도에 도달해 멈췄어요. 한도와 기존 실행 기록을 확인해야 해요.'],
 [/자동 팀 협의 한도|team handoff limit/i,'전문팀 자동 협의 횟수 한도에 도달해 추가 호출 없이 이 안건만 안전하게 보류했어요.'],
 [/자동 전달합니다|자동 전달했어요|handoff/i,'필요한 전문팀으로 자동 전달해 답변을 반영한 뒤 다음 검수를 이어가고 있어요.'],
 [/media gate|image requirement/i,'이미지 없이 전달해도 되는지 검수 결과를 확인하지 못했어요. 미디어 검수를 보완해야 해요.'],
 [/claim evidence|claim reviews|claim source/i,'고위험 주장에 필요한 근거가 부족해요. 저위험 생활 팁의 출처 부재는 자동으로 차단하지 않아요.'],
 [/disabled|not enabled|ABF_CODEX|worker disabled|CLI binary not found/i,'AI 실행기가 연결되지 않아 기다리고 있어요. 지시는 저장되어 있어요.'],
 [/공식 출처가 아직 등록되지 않았습니다|공식기관 자료를 자동 탐색했지만/i,'이 실행은 이전 정책에서 공식 자료 미등록으로 보류됐어요. 새 요청부터 검색·사용자 경험형 참고 자료를 먼저 탐색해요.'],
 [/allowlist|registered|official source|unsupported|source URL/i,'이 작업에 필요한 모델 또는 공식 자료가 등록되지 않았어요. 지원 범위를 먼저 확인해야 해요.'],
 [/timed out|timeout|network|urlopen/i,'응답을 받지 못했어요. 연결 상태와 기존 실행 결과를 확인해야 해요.'],
 [/paused|cancelled/i,'작업이 일시정지되었거나 취소됐어요.'],
 [/confirmed-result-retry|revalidate-confirmed-evidence/i,'기존 기록을 보존하고 확인이 필요한 단계부터 다시 처리하고 있어요.']];
 for(const [pattern,message]of messages)if(pattern.test(text))return message;
 for(const [key,label]of Object.entries(TEAMS))text=text.replace(new RegExp('^'+key+':\\s*'),label+': ');
 if(!/[가-힣]/.test(text))return fallback;
 return text.replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/turn\.completed/g,'').replace(/cmd_[a-z0-9]+|task_[a-z0-9]+|plan_[a-z0-9]+/g,'').slice(0,1600);
}
function commandView(c,run,tasks=[]){
 const kind=DONE.has(c.state)?'done':ACTIVE.has(c.state)?'active':['BLOCKED','FAILED','TIMEOUT','REVIEW_REQUIRED'].includes(c.state)?'problem':'waiting';
 const all=(run?.steps||[]).slice().sort((a,b)=>String(a.updated_at).localeCompare(String(b.updated_at)));
 const latest=new Map();all.filter(s=>!s.step.includes(':attempt:')).forEach(s=>latest.set(s.team,s));
 const stages=run||c.plan?.intent==='content_run'?Object.keys(TEAMS).map(team=>({team,label:TEAMS[team],state:latest.get(team)?.state||'PENDING',summary:humanText(latest.get(team)?.result,'아직 실행 기록이 없어요.')})):developmentStages(c,tasks);
 const ownTasks=tasks.filter(t=>t.command_id===c.id).sort((a,b)=>String(a.updated_at).localeCompare(String(b.updated_at)));
 const task=ownTasks.at(-1);let evidence={};try{evidence=JSON.parse(task?.evidence_json||'{}')}catch{}
 const current=[...latest.values()].reverse().find(s=>['RUNNING','BLOCKED','UNKNOWN_RECEIPT'].includes(s.state));
 let stage=STATES[c.state]||'상태 확인 중';
 if(current&&!DONE.has(c.state))stage=(TEAMS[current.team]||'담당 팀')+(kind==='problem'?' 단계에서 멈춤':kind==='waiting'?' 단계에서 대기':' 진행 중');
 else if(c.result?.team&&kind==='active')stage=(TEAMS[c.result.team]||'담당 팀')+' 진행 중';
 const completed=stages.filter(s=>s.state==='SUCCEEDED').length;
 const lastSuccess=[...latest.values()].reverse().find(s=>s.state==='SUCCEEDED');
 let outcome=lastSuccess?humanText(lastSuccess.result?.summary,'앞 단계의 처리를 마쳤어요.'):'지시를 접수했어요. 아직 완료된 처리 기록은 없어요.';
 const draftSaved=DONE.has(c.state)&&Boolean(run?.article_id||c.result?.publication==='DRAFT_ONLY');
 if(c.result?.publication==='PUBLISHED'){stage='공개 발행 완료';outcome='작성·검수된 글을 블로그에 공개했어요.'}
 else if(draftSaved){stage='검수된 초안 저장 완료';outcome='작성과 검수를 마친 글을 초안으로 저장했어요. 아직 블로그에 공개되지 않았어요.'}
 else if(DONE.has(c.state))outcome=humanText(c.result?.summary||evidence.summary,'처리가 완료되었어요.');
 else if(c.state==='REVIEW_REQUIRED')outcome=humanText(c.result?.summary||evidence.summary,'별도 작업 폴더에 수정본을 만들었어요.');
 else if(!run&&evidence.summary&&kind!=='problem')outcome=humanText(evidence.summary);
 const reason=c.result?.reason||current?.result?.summary||current?.result?.error||evidence.reason||evidence.summary||(c.result?.receiptStatus==='UNKNOWN'?'UNKNOWN':'');
 const issue=c.state==='REVIEW_REQUIRED'?'수정본은 만들어졌지만 독립 검수와 운영 반영은 아직 수행되지 않았어요.':kind==='problem'?humanText(reason,'처리가 중단됐지만 구체적인 원인 설명은 아직 기록되지 않았어요.'):'';
 let next=kind==='done'?(draftSaved?'본문 저장까지 자동 처리했어요. 공개 발행은 별도 gate에서 결정해요.':'자동 처리가 완료됐어요.'):
 kind==='problem'?'자동으로 처리할 수 있는 팀 전달·대체 주제 전환을 먼저 시도했어요. 아래 기록에 남은 안전 gate만 확인이 필요해요.':kind==='active'?'팀 간 전달과 검수 결과를 자동 반영하고 있어요.':'실행 조건이 준비되면 자동으로 이어서 처리해요.';
 if(c.state==='WAITING_APPROVAL')next='이 지시는 승인 대기 중이에요. 아래에서 해당 지시를 승인할 수 있어요.';
 if(c.state==='WAITING_FOR_QUOTA')next='일일 호출 창구가 다시 열리면 이 안건부터 자동 재개해요. 기존 기록과 새 안건은 섞지 않아요.';
 if(c.state==='CANCELLED')next='이 지시는 취소되어 더 진행하지 않아요.';
 const history=all.map(s=>({label:TEAMS[s.team]||'담당 팀',state:STATES[s.state]||'기록 확인',summary:humanText(s.result),findings:Array.isArray(s.result?.findings)?s.result.findings.map(x=>humanText(x,'')).filter(Boolean):[],time:s.updated_at}));
 for(const t of ownTasks){if(run)break;let e={};try{e=JSON.parse(t.evidence_json||'{}')}catch{}history.push({label:'작업 처리',state:STATES[t.status]||'기록 확인',summary:humanText(e.summary||e.reason),findings:[],time:t.updated_at})}
 const instruction=String(c.text||'');
 const brief=String(run?.draft?.title||instruction.replace(/https?:\/\/\S+/g,'').replace(/\s+/g,' ').trim());
 const title=brief.length>90?brief.slice(0,90)+'…':brief;
 return {id:c.id,title,instruction,kind,rawState:c.state,state:STATES[c.state]||'상태 확인 중',stage,stages,completed,outcome,issue,next,history,draft:run?.draft,source:run?.source?.url,articleId:run?.article_id,published:c.result?.publication==='PUBLISHED',created:c.created_at,updated:c.updated_at,approval:c.state==='WAITING_APPROVAL'};
}
if(typeof module!=='undefined')module.exports={TEAMS,STATES,MESSAGE_TYPES,escapeHtml,humanText,blogHref,commandView,hasUncertainCalls,newRequestKey,developmentStages};
if(typeof document!=='undefined'){
 const $=id=>document.getElementById(id),esc=escapeHtml;
 let snapshot=null,filter='all',loading=false,requestKey=null,requestSignature=null;
 let selectedId=null,selectedStage=null,followKey=null,followSignature=null;
 function selectedView(){if(!snapshot)return null;const c=snapshot.c.commands.find(c=>c.id===selectedId);return c?commandView(c,snapshot.content.runs.find(r=>r.command_id===c.id),snapshot.tasks.tasks):null;}
 function flow(v){return '<ol class="pipeline flowchart">'+v.stages.map(s=>'<li><button class="pipeline-step '+(s.state==='RUNNING'&&v.kind==='active'?'active':s.state==='SUCCEEDED'?'done':['BLOCKED','FAILED','REVIEW_REQUIRED'].includes(s.state)?'problem':'pending')+'" data-stage="'+esc(s.team)+'" data-open="'+esc(v.id)+'" aria-pressed="'+String(selectedStage===s.team)+'"><span>'+esc(s.label)+'</span><small>'+esc(STATES[s.state]||'대기')+'</small></button></li>').join('')+'</ol>';}
 function refreshDetail(){const v=selectedView();if(!v)return;const s=v.stages.find(s=>s.team===selectedStage)||v.stages.find(s=>s.state==='RUNNING'||s.state==='BLOCKED')||v.stages[0];selectedStage=s.team;$('detail-title').textContent=v.title;$('detail-flow').innerHTML=flow(v);$('detail-stage').textContent=s.label+' · '+(STATES[s.state]||'대기');$('detail-summary').textContent=s.summary||(s.state==='PENDING'?'아직 이 단계의 실행 기록은 없어요.':v.outcome);$('detail-issue').textContent=v.issue||v.next;$('detail-history').innerHTML=v.history.filter(h=>h.label===s.label||!TEAMS[s.team]).map(h=>'<p>'+esc(h.state)+' · '+esc(h.summary)+'</p>').join('');}
 function openDetail(id,stage){selectedId=id;selectedStage=stage||null;refreshDetail();if(!$('command-detail').open)$('command-detail').showModal();}
 const stamp=v=>v?new Date(v).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'기록 없음';
 const badge=(text,kind='')=>'<span class="badge '+kind+'">'+esc(text)+'</span>';
 const row=(label,value)=>'<div class="info-row"><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>';
 function renderCard(v){
 const steps=v.stages.length?'<ol class="pipeline">'+v.stages.map(s=>'<li class="pipeline-step '+(s.state==='RUNNING'&&v.kind==='active'?'active':s.state==='SUCCEEDED'?'done':s.state==='BLOCKED'?'problem':'pending')+'"><span>'+esc(s.label)+'</span><small>'+esc(STATES[s.state]||'기록 확인')+'</small></li>').join('')+'</ol>':'';
  const history=v.history.map(h=>'<li><strong>'+esc(h.label)+' · '+esc(h.state)+'</strong><p>'+esc(h.summary)+'</p>'+(h.findings.length?'<ul>'+h.findings.map(f=>'<li>'+esc(f)+'</li>').join('')+'</ul>':'')+'<small>'+esc(stamp(h.time))+'</small></li>').join('');
 const source=v.source&&/^https:\/\//.test(v.source)?'<a href="'+esc(v.source)+'" target="_blank" rel="noopener">참고 자료 보기 ↗</a>':'';
  const statusLabel=v.kind==='problem'?'확인된 차단 이유':v.kind==='active'?'자동 처리 상태':'처리 상태';
  return '<article class="request-card card '+v.kind+'" data-command-id="'+esc(v.id)+'"><div class="card-heading">'+badge(v.state,v.kind)+'<small>접수 '+esc(stamp(v.created))+'</small></div><h3><button class="request-title" data-open="'+esc(v.id)+'">'+esc(v.title)+' ↗</button></h3><div class="stage-title">'+esc(v.stage)+'</div>'+flow(v)+'<button data-open="'+esc(v.id)+'">진행 상세 · AI에게 요청</button><dl>'+row('처리한 내용',v.outcome)+(v.issue?row('문제',v.issue):'')+row(statusLabel,v.next)+'</dl>'+(v.approval?'<button data-approve="'+esc(v.id)+'">이 지시 승인</button>':'')+(v.rawState==='WAITING_FOR_QUOTA'?'<button data-quota-override="'+esc(v.id)+'">소유자 승인 · 이번 콘텐츠 1회 즉시 실행</button>':'')+(v.articleId&&!v.published?'<button data-publish="'+esc(v.articleId)+'">공개 발행</button>':'')+(v.published?'<span class="badge done">공개됨</span>':'')+(history?'<details data-key="history-'+esc(v.id)+'"><summary>처리 기록 보기</summary><ol class="history">'+history+'</ol></details>':'')+(v.draft?'<details data-key="draft-'+esc(v.id)+'"><summary>작성된 본문 읽기</summary><h4>'+esc(v.draft.title)+'</h4><div class="draft-body">'+esc(v.draft.body_markdown)+'</div>'+source+'</details>':'')+'</article>';
}
 function renderCollection(data){
  if(!data){$('collection-status').innerHTML='<div class="card">자료 수집 상태를 확인하지 못했어요.</div>';return}
  const latest=data.latestRun;
  $('collection-status').innerHTML=[
   ['일정',`매일 ${data.scheduleLocalTime} · ${data.timezone}`],
   ['수집 채널',data.channels.map(x=>({news:'뉴스',blog:'블로그',community:'커뮤니티'}[x]||x)).join(' · ')],
   ['사용 모델',`${data.model} · ${data.reasoning}`],
   ['다음 예정',data.nextRunUtc?new Date(data.nextRunUtc).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}):'계산 중'],
  ].map(([name,value])=>'<div class="stat card"><span>'+esc(name)+'</span><strong style="font-size:18px">'+esc(value)+'</strong></div>').join('');
  $('collection-runs').innerHTML=(data.runs||[]).map(run=>{
   const status=run.status==='SUCCEEDED'?'수집·정리 완료':run.status==='BLOCKED'?'확인 필요':run.status==='UNKNOWN_RECEIPT'?'사용량 확인 필요':run.status;
   const topics=run.brief?.topics||[];
   const collected=(run.id===data.latestRun?.id?(data.latestItems||[]):[]).slice(0,15);
   const topicHtml=topics.length?'<h3>콘텐츠 제작에 넘길 주제</h3>'+topics.map(topic=>'<article class="collection-item"><span class="collection-kind">'+esc(topic.category)+'</span><strong>'+esc(topic.title)+'</strong><p>'+esc(topic.summary)+'</p>'+(topic.followUpQuery?'<small>후속 검색어: '+esc(topic.followUpQuery)+'</small>':'')+'</article>').join(''):'<p class="muted">재사용 가능한 주제 브리프가 아직 없어요.</p>';
   const itemHtml=collected.length?'<details><summary>수집된 후보 '+collected.length+'개 보기</summary>'+collected.map(item=>'<article class="collection-item"><span class="collection-kind">'+esc({news:'뉴스',blog:'블로그',community:'커뮤니티'}[item.source_kind]||item.source_kind)+'</span><a href="'+esc(item.url)+'" target="_blank" rel="noopener">'+esc(item.title)+'</a><p>'+esc(item.snippet)+'</p></article>').join('')+'</details>':'';
   return '<article class="card collection-run"><div class="card-heading"><h2>'+esc(run.local_date)+' 아침 수집</h2><span class="badge '+(run.status==='SUCCEEDED'?'done':run.status==='BLOCKED'||run.status==='UNKNOWN_RECEIPT'?'problem':'')+'">'+esc(status)+'</span></div><p>'+esc(run.item_count||0)+'개 후보 · '+esc(run.model)+' · 시도 '+esc(run.attempt)+'회</p>'+(run.error?'<p class="collection-note">'+esc(humanText(run.error,'수집이 멈춰 있어요.'))+'</p>':'')+topicHtml+itemHtml+'<small>검색 상위순은 실제 조회수가 아니라 인기의 참고 신호예요. 권리 확인 전에는 초안 참고자료로만 사용합니다.</small></article>';
  }).join('')||'<div class="card empty">아직 아침 수집 기록이 없어요.</div>';
 }
 function renderProviders(data){
  const panel=document.getElementById('provider-panel');
  if(!panel){const activity=document.getElementById('activity-panel');if(!activity)return;activity.insertAdjacentHTML('beforebegin','<section id="provider-panel" class="card" aria-live="polite"><div class="section-title"><h2>실행 창구 상태</h2><small>실제 연결 여부를 확인한 결과</small></div><div id="provider-summary" class="muted"></div><div id="provider-status" class="team-grid"></div></section>')}
  const items=Array.isArray(data?.providers)?data.providers:[];
  const labels={local:'서버 작업',chat_web:'Chat 인스턴스',codex_cli:'Codex CLI'};
  const states={READY:'사용 가능',CONFIGURED_BY_RUNNER:'실행기 설정됨',UNAVAILABLE:'연결 안 됨',WAITING_LOGIN:'로그인 대기'};
  const available=items.filter(x=>['READY','CONFIGURED_BY_RUNNER'].includes(x.status)).length;
  $('provider-summary').textContent=items.length?`${available}/${items.length}개 실행 창구가 사용 가능한 상태예요. Chat 인스턴스가 확인되지 않으면 콘텐츠 작업은 안전하게 대기합니다.`:'실행 창구 상태를 확인하지 못했어요.';
  $('provider-status').innerHTML=items.map(item=>{
   const kind=item.status==='READY'||item.status==='CONFIGURED_BY_RUNNER'?'done':item.status==='UNAVAILABLE'||item.status==='WAITING_LOGIN'?'problem':'';
   return '<article class="card '+kind+'"><strong>'+esc(labels[item.provider]||item.provider)+'</strong><div>'+esc(states[item.status]||'상태 확인 필요')+'</div><small>'+esc(humanText(item.reason,'설명 없음'))+'</small></article>';
  }).join('')||'<p class="muted">등록된 실행 창구가 없어요.</p>';
 }
 const baseRenderCard=renderCard;
 renderCard=v=>baseRenderCard(v).replace('</h3>','</h3>'+(v.title!==v.instruction?'<details data-key="instruction-'+esc(v.id)+'"><summary>내 지시 원문 보기</summary><p>'+esc(v.instruction)+'</p></details>':''));
 const rendered=new WeakMap();
 function preserveRender(box,html){if(rendered.get(box)===html&&$('connection-error').hidden)return;const open=new Set([...box.querySelectorAll('details[open]')].map(d=>d.dataset.key));box.innerHTML=html;rendered.set(box,html);box.querySelectorAll('details').forEach(d=>d.open=open.has(d.dataset.key))}
 function render(){
  if(!snapshot)return;const {s,c,r,t,u,p,m,content,tasks,collection,providers}=snapshot;
  const ready=Boolean(s.runnerReady||r.ready||r.status==='READY');
  $('runtime-live').textContent=ready?'실행기 연결됨 · 아래에서 지시별 진행 상황을 확인하세요.':'실행기 연결 대기 · 접수된 지시는 보관되어 있어요.';
  const runs=new Map(content.runs.map(x=>[x.command_id,x]));
  const views=c.commands.map(cmd=>commandView(cmd,runs.get(cmd.id),tasks.tasks));
  const counts={active:0,problem:0,done:0,waiting:0};views.forEach(v=>counts[v.kind]++);
  $('stats').innerHTML=[['진행 중',counts.active],['확인 필요',counts.problem],['완료',counts.done],['대기',counts.waiting]].map(([name,n])=>'<div class="stat card"><span>'+name+'</span><strong>'+n+'</strong></div>').join('');
  const unknown=hasUncertainCalls(content.runs);
  $('execution-notice').hidden=!unknown;$('execution-notice').textContent='일부 과거 작업에 미확정 기록이 있어요. 해당 작업만 분리하며 새 지시와는 별개로 처리해요.';
  const rank={active:0,problem:1,waiting:2,done:3};
  const visible=views.filter(v=>filter==='all'||v.kind===filter).sort((a,b)=>rank[a.kind]-rank[b.kind]||String(b.created).localeCompare(String(a.created)));
  preserveRender($('requests'),visible.map(renderCard).join('')||'<p class="empty">이 분류에 해당하는 지시가 없어요.</p>');
  const quarantined=content.quarantine||[];
  const quarantineBox=$('quarantine');
  quarantineBox.hidden=!quarantined.length;
  quarantineBox.innerHTML=quarantined.length
   ? '<h3>미확정 호출 격리</h3><p>이 기록은 삭제하거나 성공 처리하지 않았어요. 중복 실행을 막기 위해 정상 작업과 분리해 두었습니다.</p>'+quarantined.map(q=>'<article class="request-card problem"><div class="card-heading"><span class="badge problem">확인 필요</span><small>'+esc(stamp(q.updated_at))+'</small></div><h3>'+esc(TEAMS[q.team]||q.team)+' · '+esc(q.step)+'</h3><dl>'+row('중단 사유',humanText(q.reason,'결과와 사용량을 확인하지 못했어요.'))+row('원래 지시',q.command_text||'기록 없음')+row('사용량','미확정 · 모델/입력/출력 토큰을 아직 확인할 수 없음')+row('찾는 방법','Codex 사용량 화면에서 해당 시각 전후의 Sol/설계 호출을 대조하세요.')+'</dl><a class="button" href="https://chatgpt.com/codex/settings/usage" target="_blank" rel="noopener">Codex 사용량 열기 ↗</a></article>').join('')
   : '';
  preserveRender($('content-runs'),views.filter(v=>runs.has(v.id)).map(renderCard).join('')||'<p class="empty">아직 제작한 콘텐츠가 없어요.</p>');
  $('team-list').innerHTML=t.teams.map(team=>{const active=content.runs.flatMap(x=>x.steps).find(x=>x.team===team.id&&x.state==='RUNNING'&&views.some(v=>v.id===x.command_id&&v.kind==='active'));const model=String(team.model_role).includes('terra')?'Terra · 보통':String(team.model_role).includes('luna')?'Luna · 가볍게':'별도 설정';return '<article class="card"><h3>'+esc(TEAMS[team.id]||team.label)+'</h3>'+badge(active?'작업 중':'대기',active?'active':'')+'<p>'+esc(model)+'</p></article>'}).join('');
  $('message-list').innerHTML=m.messages.slice(0,30).map(msg=>'<article class="message"><strong>'+esc(MESSAGE_TYPES[msg.type]||'팀 기록')+' · '+esc(TEAMS[msg.sender]||'사용자')+' → '+esc(TEAMS[msg.recipient]||'사용자')+'</strong><p>'+esc(humanText(msg.body))+'</p><small>'+esc(stamp(msg.created_at))+'</small></article>').join('')||'<p>아직 팀 대화가 없어요.</p>';
  const confirmed=u.ledgers.filter(x=>x.ledger==='codex_subscription'&&x.status==='CONFIRMED');const total=confirmed.reduce((sum,x)=>sum+x.input_tokens+x.output_tokens,0);
  $('usage-list').innerHTML='<dl>'+row('확인된 AI 사용량',total.toLocaleString()+' 토큰')+row('집계 범위','프로젝트에 기록된 호출만 포함해요. 계정 전체 잔여 한도는 아니에요.')+row('API 별도 비용',u.api.status==='NOT_CONNECTED'?'별도 유료 API는 연결하지 않았어요.':'별도 API 장부 확인이 필요해요.')+row('미확정 호출',unknown?'결과와 사용량 확인이 필요한 호출이 있어요.':'현재 콘텐츠 기록에서 미확정 호출은 없어요.')+'</dl>';
 $('policy-list').innerHTML='<dl>'+row('자동 공개 발행',p.autoPublishEnabled?'켜짐':'꺼짐 · 초안만 저장')+row('이미지 생성',p.imageGenerationEnabled?'켜짐':'꺼짐')+row('하루 발행 한도','제한 없음 · 공개 게이트는 유지')+row('발행 일시정지',s.flags?.['content-publication']?'일시정지 중':'일시정지 아님')+row('장애 감시',s.heartbeats?.find(h=>h.component==='watchdog')?.status==='HEALTHY'?'로컬 감시 동작 중':'감시 상태 확인 필요')+'</dl>';
  $('auto-publish').textContent=p.autoPublishEnabled?'자동 발행 끄기':'자동 발행 켜기';
  renderCollection(collection);
  renderProviders(providers);
  if(!$('target').options.length){$('target').innerHTML=Object.entries(TEAMS).map(([id,name])=>'<option value="'+id+'">'+name+(id==='pm'?' · 기본 창구':'')+'</option>').join('');$('target').value='pm';}
  $('last-updated').textContent='마지막 확인 '+new Date().toLocaleTimeString('ko-KR');
  if($('command-detail').open)refreshDetail();
 }
 async function api(path,method='GET',payload){const response=await fetch(path,{method,headers:{'Content-Type':'application/json'},...(payload?{body:JSON.stringify(payload)}:{})});const body=await response.json();if(!response.ok)throw Error(humanText(body.error,'요청을 처리하지 못했어요. 잠시 후 다시 확인해 주세요.'));return body}
 async function load(){if(loading)return;loading=true;try{const [s,c,r,t,u,p,m,content,tasks,collection,providers]=await Promise.all(['/control/health','/control/commands','/control/runner','/control/teams','/control/usage','/control/policy','/control/messages','/control/content','/control/tasks','/control/collection','/control/providers'].map(path=>api(path)));snapshot={s,c,r,t,u,p,m,content,tasks,collection,providers};render();$('connection-error').hidden=true}catch{$('connection-error').hidden=false;$('connection-error').textContent='서버와 연결이 끊겼어요. 아래는 마지막으로 확인한 기록이며, 현재 진행 상태는 확인되지 않았어요.';document.querySelectorAll('.pipeline-step.active').forEach(x=>{x.classList.remove('active');x.classList.add('pending')})}finally{loading=false}}
 $('blog-link').href=blogHref(location.href);
 $('command-form').insertAdjacentHTML('afterbegin','<label>업무 종류<select id="request-kind"><option value="auto">PM이 판단</option><option value="development">프로젝트 수정 · 개발</option><option value="content_run">새 콘텐츠 제작</option><option value="read_only">확인 · 설명만</option></select></label>');
 document.addEventListener('click',event=>{const button=event.target.closest('[data-open]');if(button)openDetail(button.dataset.open,button.dataset.stage)});
 $('close-detail').addEventListener('click',()=>$('command-detail').close());
 $('follow-form').addEventListener('submit',async event=>{event.preventDefault();const button=$('send-follow');if(button.disabled)return;button.disabled=true;const payload={text:$('follow-text').value,requestKind:$('follow-kind').value,stage:selectedStage,targetTeam:'pm'};const signature=JSON.stringify([selectedId,payload]);try{if(signature!==followSignature){followKey=newRequestKey(crypto);followSignature=signature}await api('/control/commands/'+encodeURIComponent(selectedId)+'/follow-up','POST',{...payload,clientRequestId:'follow-'+followKey});$('follow-result').textContent='연결된 새 작업으로 접수했어요. 기존 작업은 바꾸거나 중복 실행하지 않아요.';$('follow-text').value='';followSignature=null;await load()}catch(error){$('follow-result').textContent=error.message}finally{button.disabled=false}});
 document.querySelectorAll('[data-filter]').forEach(button=>button.addEventListener('click',()=>{filter=button.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.setAttribute('aria-pressed',String(x===button)));render()}));
 document.querySelectorAll('[data-tab]').forEach(button=>button.addEventListener('click',()=>{document.querySelectorAll('.tab-panel').forEach(x=>x.hidden=x.id!==button.dataset.tab);document.querySelectorAll('[data-tab]').forEach(x=>x.setAttribute('aria-selected',String(x===button)))}));
 $('new-command').addEventListener('click',()=>{document.querySelector('[data-tab="overview"]').click();$('quick-command').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});$('text').focus()});
 document.addEventListener('click',async event=>{const button=event.target.closest('[data-approve],[data-publish],[data-quota-override]');if(!button)return;button.disabled=true;try{if(button.dataset.approve){await api('/control/commands/'+encodeURIComponent(button.dataset.approve)+'/approve','POST',{});$('control-result').textContent='지시 승인을 기록했어요.'}else if(button.dataset.quotaOverride){await api('/control/commands/'+encodeURIComponent(button.dataset.quotaOverride)+'/quota-override','POST',{});$('control-result').textContent='소유자 승인으로 이번 콘텐츠 1회 실행을 시작했어요.'}else{await api('/control/content/'+encodeURIComponent(button.dataset.publish)+'/publish','POST',{});$('control-result').textContent='글을 공개 발행했어요.'}await load()}catch(error){$('control-result').textContent=error.message}finally{button.disabled=false}});
 document.querySelectorAll('[data-operation]').forEach(button=>button.addEventListener('click',async()=>{button.disabled=true;try{await api('/control/'+button.dataset.operation,'POST',{scope:'content-publication'});$('control-result').textContent=button.dataset.operation==='pause'?'공개 발행을 일시정지했어요.':'발행 일시정지를 해제했어요. 기존 검수·발행 정책은 그대로 적용돼요.';await load()}catch(error){$('control-result').textContent=error.message}finally{button.disabled=false}}));
 $('command-form').addEventListener('submit',async event=>{
  event.preventDefault();const button=$('submit-command');if(button.disabled)return;
  const payload={targetTeam:$('target').value,priorityHint:$('priority').value,text:$('text').value,requestKind:$('request-kind').value};
  const signature=JSON.stringify(payload);button.disabled=true;
  try{
   if(signature!==requestSignature||!requestKey){requestKey=newRequestKey(crypto);requestSignature=signature}
   await api('/control/commands','POST',{...payload,clientRequestId:'ui-'+requestKey});
   $('submit-result').textContent='지시를 접수했어요. 아래 진행 상황에서 확인해 주세요.';
   $('text').value='';requestKey=null;requestSignature=null;filter='all';
   document.querySelector('[data-filter="all"]').click();await load();
   $('activity-panel').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  }catch(error){$('submit-result').textContent=humanText(error.message,'요청을 처리하지 못했어요.')+' 접수 확인이 안 된 경우 다시 누르면 같은 지시로 확인해요.'}
  finally{button.disabled=false}
 });
 $('auto-publish').addEventListener('click',async()=>{const enabled=$('auto-publish').textContent.includes('켜기');$('auto-publish').disabled=true;try{await api('/control/policy/auto-publish','POST',{enabled});$('control-result').textContent=enabled?'자동 발행을 켰어요.':'자동 발행을 껐어요.';await load()}catch(error){$('control-result').textContent=error.message}finally{$('auto-publish').disabled=false}});
 $('run-collection').addEventListener('click',async()=>{const button=$('run-collection');if(button.disabled)return;button.disabled=true;try{const result=await api('/control/collection/run','POST',{force:true});const run=result.run||{};$('control-result').textContent=run.status==='SUCCEEDED'?'아침 자료 수집과 Sol 주제 정리를 마쳤어요.':run.status==='BLOCKED'?'자료 수집이 보류됐어요. 화면의 이유를 확인해 주세요.':'자료 수집 상태를 확인했어요.';await load()}catch(error){$('control-result').textContent=humanText(error.message,'자료 수집을 실행하지 못했어요.')}finally{button.disabled=false}});
 setInterval(load,5000);load();
}
