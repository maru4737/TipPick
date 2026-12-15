from __future__ import annotations

import json
import os
import fcntl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .store import ConflictError, ControlStore, StoreError, ValidationError
from .runner import CodexRunner, RunnerBlocked, RunnerConfig, semantic_status
from .operations import operation_kind, handle_operation
from src.content.orchestrator import ContentOrchestrator, MANUAL_QUOTA_OVERRIDE_MAX_CALLS
from src.content.collection import SourceCollectionService
from src.blog.store import PublishGateError
from src.content.worker import ContentWorker
from .provider_status import provider_status


WEB_HTML = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Blog Factory · 업무 지시 센터</title>
<style>
:root{color-scheme:dark;--bg:#0b1220;--card:#172033;--card-soft:#111a2b;--muted:#c5d0df;--accent:#67e8f9;--warn:#fbbf24;--bad:#fb7185;--ok:#86efac}
*{box-sizing:border-box}html{overflow-x:hidden}body{margin:0;background:var(--bg);color:#f8fafc;font:16px/1.7 system-ui,sans-serif}main{width:min(100%,1250px);margin:0 auto;padding:32px 24px 48px}h1{margin:0 0 6px;font-size:30px;line-height:1.25}h2{font-size:21px;line-height:1.35;margin:0 0 14px}.muted{color:var(--muted)}.hero-header{display:flex;justify-content:space-between;align-items:flex-end;gap:20px;margin-bottom:24px}.notice{border:1px solid #52627a;border-radius:14px;padding:14px 16px;margin:16px 0 20px;background:var(--card-soft)}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}.card{background:var(--card);border:1px solid #52627a;border-radius:14px;padding:20px;min-width:0}.wide{grid-column:span 2}.command-hero{border-color:#0891b2;box-shadow:0 8px 28px #02061766}.section-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:16px}.field-help{margin:-6px 0 14px;color:var(--muted)}.stat{font-size:28px;font-weight:800;overflow-wrap:anywhere}.tag{display:inline-block;border-radius:999px;padding:3px 10px;background:#334155;margin:2px;font-size:13px}.ok{color:var(--ok)}.bad{color:var(--bad)}button,input,select,textarea{max-width:100%;border-radius:9px;border:1px solid #64748b;background:#0f172a;color:#f8fafc;padding:11px 13px;font:inherit;font-size:16px}button{background:#0e7490;border-color:#22d3ee;cursor:pointer;font-weight:700;min-height:48px}button:hover{background:#0891b2}button.secondary{background:#334155;border-color:#94a3b8}button.quick-action{background:#0f766e;border-color:#5eead4;padding:12px 18px;white-space:nowrap}textarea{display:block;width:100%;min-height:128px;resize:vertical;line-height:1.6}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.row>*{min-width:0}label{display:grid;gap:6px;min-width:160px;flex:1;font-weight:700}.list{max-height:460px;overflow:auto}.item{padding:13px 0;border-bottom:1px solid #40516a;overflow-wrap:anywhere;font-size:15px}.item:last-child{border-bottom:0}pre{max-width:100%;white-space:pre-wrap;overflow:auto;word-break:break-word;margin:6px 0;color:#e2e8f0;font-size:14px}.tabs{display:flex;gap:10px;margin:24px 0;overflow-x:auto;white-space:nowrap;padding-bottom:5px;scrollbar-width:thin}.tab{background:transparent;border-color:#64748b;flex:0 0 auto}.tab.active{background:#0e7490;border-color:#67e8f9}.tab-panel> .grid{margin-top:16px}@media(max-width:800px){main{padding:24px 14px 36px}.grid{grid-template-columns:1fr 1fr}.wide{grid-column:span 2}.hero-header{align-items:flex-start;flex-direction:column}.quick-action{width:100%}}@media(max-width:640px){main{padding:18px 12px 30px}h1{font-size:25px}h2{font-size:19px}.grid{grid-template-columns:1fr}.wide{grid-column:span 1}.card{padding:16px}.section-heading{display:block}.row{align-items:stretch}.row>*,.row label{width:100%;flex:1 1 100%;min-width:0}label{min-width:0}button{width:100%}.tabs{gap:7px;margin:18px 0}.tab{width:auto}.stat{font-size:22px}.notice{padding:12px}.list{max-height:none}}
</style></head><body><main>
<header class="hero-header"><div><h1>AI Blog Factory · 업무 지시 센터</h1><div class="muted">운영 현황과 팀 작업을 관리합니다.</div></div><button class="quick-action" onclick="document.getElementById('quick-command').scrollIntoView({behavior:'smooth'})">+ 새 업무 지시</button></header>
<div class="notice"><div class="row"><strong>운영 제어</strong><button class="secondary" onclick="control('pause','content-publication')">발행 일시정지</button><button class="secondary" onclick="control('resume','content-publication')">발행 재개</button><span id="control-result" class="muted"></span></div></div>
<div class="tabs"><button class="tab active" data-tab="overview">현황</button><button class="tab" data-tab="orchestra">AI 오케스트라</button><button class="tab" data-tab="commands">업무 지시</button><button class="tab" data-tab="teams">팀/대화</button><button class="tab" data-tab="usage">비용·정책</button></div>
<section id="overview" class="tab-panel"><div id="quick-command" class="card command-hero"><div class="section-heading"><div><h2>새 업무 지시</h2><p class="field-help">원하는 팀과 우선순위를 선택하고 업무 내용을 입력하면 바로 접수됩니다.</p></div><span class="tag">바로 접수</span></div><form id="command-form"><div class="row"><label>대상 팀<select id="target"></select></label><label>우선순위<select id="priority"><option>normal</option><option>high</option><option>low</option></select></label></div><label>업무 내용<textarea id="text" maxlength="8000" required placeholder="예: 현재 개발 상태와 미구현 항목을 실제 근거와 함께 정리해줘"></textarea></label><div class="row"><button>업무 지시 접수</button><span id="submit-result" class="muted"></span></div></form></div><div id="execution-notice" class="notice" hidden></div><div id="stats" class="grid"></div><div class="grid"><div class="card wide"><h2>시스템 상태</h2><div id="system" class="list"></div></div><div class="card wide"><h2>최근 지시</h2><div id="events" class="list"></div></div></div></section>
<section id="orchestra" class="tab-panel" hidden><div id="orchestra-summary" class="grid"></div><div class="grid" style="margin-top:12px"><div class="card wide"><h2>오케스트레이션 흐름</h2><div id="orchestra-flow" class="list"></div></div><div class="card wide"><h2>실행 경계</h2><div id="orchestra-boundary" class="list"></div></div></div><div class="grid" style="margin-top:12px"><div class="card wide"><h2>팀 런타임</h2><div id="orchestra-teams" class="list"></div></div><div class="card wide"><h2>작업 런타임</h2><div id="orchestra-tasks" class="list"></div></div></div></section>
<section id="commands" class="tab-panel" hidden><div class="grid"><div class="card wide"><h2>업무 지시 안내</h2><p>업무 지시는 현황 화면 상단의 <strong>새 업무 지시</strong> 입력창에서 접수합니다.</p><button class="quick-action" onclick="document.querySelector('[data-tab=overview]').click();document.getElementById('quick-command').scrollIntoView({behavior:'smooth'})">지시 입력창 열기</button></div><div class="card wide"><h2>지시 목록</h2><div id="command-list" class="list"></div></div></div></section>
<section id="teams" class="tab-panel" hidden><div class="grid"><div class="card wide"><h2>팀 조직</h2><div id="team-list" class="list"></div></div><div class="card wide"><h2>팀 메시지 타임라인</h2><div id="message-list" class="list"></div></div></div></section>
<section id="usage" class="tab-panel" hidden><div class="grid"><div class="card wide"><h2>사용량 장부</h2><div id="usage-list" class="list"></div></div><div class="card wide"><h2>정책</h2><div id="policy-list" class="list"></div></div></div></section>
<footer class="muted" style="margin-top:24px">상태·비용·증적은 ControlStore에서 조회합니다. MOCK_ONLY/NOT_CONNECTED는 실제 실행이 아님을 뜻합니다.</footer>
</main><script>
const $=id=>document.getElementById(id);
async function control(action,scope){try{let j=await api('/control/'+action,{method:'POST',body:JSON.stringify({scope})});$('control-result').textContent=scope+' '+(j.paused?'일시정지':'재개')+' 완료';await load()}catch(e){$('control-result').textContent='실패: '+e.message;$('control-result').className='bad'}}
async function api(path,opt={}){opt.headers={...(opt.headers||{}),'Content-Type':'application/json'};let r=await fetch(path,opt);let j=await r.json().catch(()=>({}));if(!r.ok)throw Error(j.error||r.statusText);return j}
function esc(v){return String(v??'').replace(/[&<>'"]/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[x]))}
function tag(v){return '<span class="tag">'+esc(v)+'</span>'} function time(v){return v?new Date(v).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'}):'-'}
async function approveCommand(id){try{await api('/control/commands/'+encodeURIComponent(id)+'/approve',{method:'POST',body:'{}'});await load()}catch(e){$('control-result').textContent='승인 실패: '+e.message;$('control-result').className='bad'}}
function addApprovalButtons(c){document.querySelectorAll('#command-list .item').forEach((item,index)=>{const command=c.commands[index];if(!command||command.state!=='WAITING_APPROVAL')return;const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent='소유자 승인 후 재실행';button.addEventListener('click',()=>approveCommand(command.id));item.appendChild(button)})}
const baseRender=render;render=(...args)=>{baseRender(...args);addApprovalButtons(args[1])}
async function load(){try{let [s,c,t,m,u,p,o,r,v]=await Promise.all([api('/control/health'),api('/control/commands'),api('/control/teams'),api('/control/messages'),api('/control/usage'),api('/control/policy'),api('/control/orchestration'),api('/control/runner'),api('/control/providers')]);render(s,c,t,m,u,p,o,r,v)}catch(e){$('control-result').textContent='연결 실패: '+e.message;$('control-result').className='bad'}}
function render(s,c,t,m,u,p,o,r){$('stats').innerHTML=[['명령',c.commands?.length||0],['Runner',r.status],['외부 모니터',s.externalMonitor],['모델 호출',s.modelCalls]].map(x=>'<div class="card"><div class="muted">'+esc(x[0])+'</div><div class="stat">'+esc(x[1])+'</div></div>').join('');$('system').innerHTML='<pre>'+esc(JSON.stringify(s,null,2))+'</pre>';const pending=c.commands.find(x=>x.state==='WAITING_APPROVAL'||x.state==='WAITING_FOR_RUNNER');if(pending){const approval=pending.state==='WAITING_APPROVAL';$('execution-notice').hidden=false;$('execution-notice').innerHTML='<strong>지시 상태: '+(approval?'승인 대기':'실행기 연결 대기')+'</strong><div>'+esc(pending.text)+'</div><small class="muted">'+(approval?'콘텐츠·정책 범위는 소유자 승인 후 실행됩니다.':'현재 실제 AI/DevRunner가 연결되지 않아 모델 호출이 발생하지 않습니다.')+' 명령 ID: '+esc(pending.id)+'</small>'}else{$('execution-notice').hidden=true}$('events').innerHTML=c.commands.slice(0,8).map(x=>'<div class="item">'+tag(x.state)+tag(x.target_team)+' <strong>'+esc(x.id)+'</strong><div>'+esc(x.text)+'</div><small class="muted">'+time(x.created_at)+'</small></div>').join('')||'<div class="muted">아직 접수된 지시가 없습니다.</div>';$('command-list').innerHTML=c.commands.map(x=>'<div class="item"><div>'+tag(x.state)+tag(x.target_team)+' <strong>'+esc(x.id)+'</strong></div><div>'+esc(x.text)+'</div><small class="muted">'+time(x.created_at)+' · client '+esc(x.client_request_id)+'</small></div>').join('')||'<div class="muted">없음</div>';$('team-list').innerHTML=t.teams.map(x=>'<div class="item"><strong>'+esc(x.label)+'</strong> '+tag(x.id)+tag(x.status)+'<div class="muted">'+esc(x.model_role)+'</div></div>').join('');$('message-list').innerHTML=m.messages.map(x=>'<div class="item">'+tag(x.type)+' '+esc(x.sender)+' → '+esc(x.recipient)+'<div>'+esc(x.body)+'</div><small class="muted">'+time(x.created_at)+'</small></div>').join('')||'<div class="muted">아직 메시지가 없습니다.</div>';$('usage-list').innerHTML='<pre>'+esc(JSON.stringify(u,null,2))+'</pre>';$('policy-list').innerHTML='<pre>'+esc(JSON.stringify(p,null,2))+'</pre>';if(!$('target').options.length)$('target').innerHTML=t.teams.map(x=>'<option value="'+esc(x.id)+'">'+esc(x.label)+' ('+esc(x.id)+')</option>').join('');$('orchestra-summary').innerHTML=[['구성 팀',o.teams.length],['실행 모드',o.mode],['실행기',r.status],['허용 모델',o.allowedModels.join(', ')],['차단 모델',o.deniedModels.join(', ')],['토론 상한',o.limits.discussionMessages+' messages']].map(x=>'<div class="card"><div class="muted">'+esc(x[0])+'</div><div class="stat" style="font-size:18px">'+esc(x[1])+'</div></div>').join('');$('orchestra-flow').innerHTML=o.flow.map(x=>'<div class="item">'+tag(x.status)+' <strong>'+esc(x.label)+'</strong><div class="muted">'+esc(x.id)+'</div></div>').join('');$('orchestra-boundary').innerHTML='<div class="item"><strong>정직한 실행 상태</strong><div>'+esc(o.reason)+'</div></div><div class="item"><strong>Codex runner</strong><div>'+esc(r.reason||r.status)+'</div></div><div class="item"><strong>실제 모델 호출</strong><div>'+esc(s.modelCalls)+'</div></div><div class="item"><strong>비용 경계</strong><div>Codex 구독/운영 API 장부 분리, 미확정 usage는 HOLD</div></div>';$('orchestra-teams').innerHTML=o.teams.map(x=>'<div class="item"><strong>'+esc(x.label)+'</strong> '+tag(x.status)+'<div>'+esc(x.model_role)+'</div></div>').join('');$('orchestra-tasks').innerHTML=o.tasks.map(x=>'<div class="item">'+tag(x.status)+' '+tag(x.model)+'<strong>'+esc(x.title)+'</strong><div class="muted">'+esc(x.task_id)+' · '+time(x.updated_at)+'</div></div>').join('')||'<div class="muted">아직 생성된 작업이 없습니다.</div>'}
$('command-form').addEventListener('submit',async e=>{e.preventDefault();try{let id='ui-'+crypto.randomUUID();let j=await api('/control/commands',{method:'POST',body:JSON.stringify({clientRequestId:id,targetTeam:$('target').value,priorityHint:$('priority').value,text:$('text').value})});$('submit-result').textContent='접수됨: '+j.command.id+' ('+j.command.state+')';$('text').value='';await load()}catch(e){$('submit-result').textContent='실패: '+e.message;$('submit-result').className='bad'}});
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>{document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));b.classList.add('active');document.querySelectorAll('.tab-panel').forEach(x=>x.hidden=x.id!==b.dataset.tab)});setInterval(load,5000);load();
</script></body></html>"""


def compose_health(store_status: dict[str, Any], runner_info: dict[str, Any]) -> dict[str, Any]:
    """Expose live runner capability instead of the bootstrap-era mock labels."""
    result = dict(store_status)
    ready = bool(runner_info.get("ready"))
    result.update(
        {
            "runner": "CODEX_CLI / READY" if ready else "MOCK_ONLY / WAITING_FOR_RUNNER",
            "runnerReady": ready,
            "runnerStatus": runner_info.get("status"),
            "runnerReason": runner_info.get("reason"),
            "modelCalls": "READY_ALLOWLISTED_ONLY" if ready else "DISABLED_UNTIL_RUNNER_READY",
        }
    )
    return result


# The initial bootstrap UI shipped as one compact HTML literal. Keep the page
# self-contained, but add the live activity surface and honest runtime labels
# here so the server and browser update atomically on every poll.
WEB_HTML = WEB_HTML.replace(
    "</style>",
    ".runtime-line{display:flex;align-items:center;gap:8px;min-height:28px}.live-dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 0 0 #86efac99;animation:pulse 1.8s infinite}.live-dot.idle{background:#94a3b8;box-shadow:none;animation:none}.live-dot.warn{background:var(--warn)}.activity-panel{border-color:#0891b2}.pipeline{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin-top:14px}.pipeline-step{position:relative;text-align:center;border:1px solid #475569;border-radius:10px;padding:9px 6px;background:#0f172a;font-size:13px}.pipeline-step.active{border-color:#22d3ee;background:#083344;box-shadow:0 0 18px #22d3ee33}.pipeline-step.done{border-color:#22c55e;background:#052e16}.pipeline-step.pending{opacity:.72}.pipeline-step.active::after{content:'';position:absolute;inset:0;border-radius:10px;border:1px solid #67e8f9;animation:scan 1.4s linear infinite}.pipeline-step.active .progress-sweep{display:block}.pipeline-step:not(.active) .progress-sweep{display:none}.progress-sweep{height:4px;background:#1e293b;border-radius:99px;overflow:hidden;margin-top:8px}.progress-sweep::after{content:'';display:block;height:100%;width:35%;background:linear-gradient(90deg,transparent,#67e8f9,transparent);animation:sweep 1.2s linear infinite}@keyframes pulse{0%,100%{box-shadow:0 0 0 0 #86efac99}50%{box-shadow:0 0 0 8px transparent}}@keyframes scan{0%{opacity:.1;transform:scale(.98)}50%{opacity:.7}100%{opacity:.1;transform:scale(1.02)}}@keyframes sweep{from{transform:translateX(-120%)}to{transform:translateX(320%)}}@media(prefers-reduced-motion:reduce){.live-dot,.pipeline-step.active::after,.progress-sweep::after{animation:none}}@media(max-width:800px){.pipeline{grid-template-columns:repeat(3,minmax(0,1fr))}}@media(max-width:640px){.pipeline{grid-template-columns:repeat(2,minmax(0,1fr))}}",
    1,
)
WEB_HTML = WEB_HTML.replace(
    '<div class="muted">운영 현황과 팀 작업을 관리합니다.</div></div>',
    '<div class="muted">운영 현황과 팀 작업을 관리합니다.</div><div id="runtime-live" class="runtime-line" aria-live="polite"><span class="live-dot idle"></span><span>상태 확인 중…</span></div></div>',
    1,
)
WEB_HTML = WEB_HTML.replace(
    '원하는 팀과 우선순위를 선택하고 업무 내용을 입력하면 바로 접수됩니다.',
    '개발·검수 지시는 바로 실행됩니다. 콘텐츠 발행·정책 변경은 안전상 승인 대기됩니다.',
    1,
)
WEB_HTML = WEB_HTML.replace(
    '<div id="execution-notice" class="notice" hidden></div><div id="stats"',
    '<div id="execution-notice" class="notice" hidden></div><div id="activity-panel" class="card activity-panel" hidden><div class="section-heading"><div><h2>실시간 작업 파이프라인</h2><div id="activity-summary" class="muted"></div></div><span id="activity-state" class="tag"></span></div><div id="pipeline" class="pipeline"></div></div><div id="stats"',
    1,
)
WEB_HTML = WEB_HTML.replace(
    "const baseRender=render;render=(...args)=>{baseRender(...args);addApprovalButtons(args[1])}",
    r'''function updateActivity(s,c,o,r){const ready=Boolean(s.runnerReady||r.ready||r.status==='READY');const liveStates=new Set(['RECEIVED','QUEUED','PLANNING','READY','RUNNING','VERIFYING']);const active=c.commands.find(x=>liveStates.has(x.state)||x.state==='WAITING_APPROVAL'||x.state==='WAITING_FOR_RUNNER');const state=active?.state||(ready?'IDLE':'WAITING_FOR_RUNNER');const stages=[['intake','업무 접수'],['plan','계획·정책'],['dispatch','팀 배정'],['execute','모델 실행'],['verify','독립 검수'],['report','결과 보고']];const order={RECEIVED:0,QUEUED:1,PLANNING:1,WAITING_APPROVAL:1,READY:2,RUNNING:3,VERIFYING:4,SUCCEEDED:5,WAITING_FOR_RUNNER:2};const current=order[state]??-1;$('activity-panel').hidden=false;$('activity-state').textContent=state;$('activity-summary').textContent=active?active.id+' · '+active.text:(ready?'실행 가능한 작업이 없습니다. 새 개발·검수 지시를 기다리는 중입니다.':'실행기 연결을 기다리는 중입니다. 접수 내용은 DB에 보존됩니다.');const warn=state==='WAITING_APPROVAL'||state==='WAITING_FOR_RUNNER';$('runtime-live').innerHTML='<span class="live-dot '+(warn?'warn':state==='IDLE'?'idle':'')+'"></span><span>'+esc(ready?'Codex runner READY · 허용 모델만 실행':'실행기 대기 · 접수와 증적 보존 중')+'</span>';$('pipeline').innerHTML=stages.map((x,i)=>{const cls=i<current?'done':i===current?'active':'pending';return '<div class="pipeline-step '+cls+'"><strong>'+esc(x[1])+'</strong><div class="muted">'+esc(x[0])+'</div><div class="progress-sweep"></div></div>'}).join('')}const baseRender=render;render=(...args)=>{baseRender(...args);addApprovalButtons(args[1]);updateActivity(...args)}''',
    1,
)
WEB_HTML = WEB_HTML.replace(
    "<footer class=\"muted\" style=\"margin-top:24px\">상태·비용·증적은 ControlStore에서 조회합니다. MOCK_ONLY/NOT_CONNECTED는 실제 실행이 아님을 뜻합니다.</footer>",
    "<footer class=\"muted\" style=\"margin-top:24px\">상태·비용·증적은 ControlStore에서 조회합니다. 실행 중인 단계는 파이프라인 애니메이션으로 표시하며, 콘텐츠·정책 변경은 승인 대기 상태를 유지합니다.</footer>",
    1,
)
WEB_HTML = WEB_HTML.replace("</head>", "</style></head>", 1)
from .owner_ui import render_owner_page
WEB_HTML = render_owner_page()


def classify_intent(text: str) -> str:
    normalized = text.lower()
    if operation_kind(text):
        return 'operations'
    if any(word in normalized for word in ('읽기 전용', '수정하지 말', '수정하지 마', '설명만', '확인만')):
        return 'read_only'
    read_markers = ("어디까지", "현재 상태", "현황", "상태 보여", "상태를 보여", "status", "진척도")
    action_markers = ("구현", "개발", "작성", "수정", "추가", "진행해", "돌려", "실행해", "만들어")
    if any(marker in normalized for marker in read_markers) and not any(marker in normalized for marker in action_markers):
        return "read_only"
    if any(word in normalized for word in ("정지", "중지", "pause")) and not any(marker in normalized for marker in action_markers):
        return "read_only"
    if any(word in normalized for word in ("정책 변경", "예산", "수량", "발행 시간", "내일부터", "매일")):
        return "policy_change"
    if any(word in normalized for word in ('ui', 'ux', '버그', '코드', '기능', '레이아웃', '버튼', '사이드바', '디자인', '프로젝트', '개발', '구현', '뜯어고', '리디자인')):
        return 'development'
    content_markers = (
        "발행", "게시", "콘텐츠", "글", "게시글", "포스팅", "블로그", "원고", "기사",
        "글로", "내용으로", "주제로 작성", "글 작성", "글을 만들어", "글로 만들어",
    )
    if any(word in normalized for word in content_markers):
        return "content_run"
    return "development"


class ControlService:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._instance_lock = self.db_path.with_suffix('.runner.lock').open('a')
        try:
            fcntl.flock(self._instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._instance_lock.close()
            raise RuntimeError('another ControlService owns this database')
        self.store = ControlStore(self.db_path)
        self.runner = CodexRunner(RunnerConfig.from_env(Path.cwd()))
        self.content = ContentOrchestrator(self.store, ContentWorker(self.runner), self.db_path.parent / 'blog.sqlite3')
        self.collection = SourceCollectionService(self.store, self.content.worker)
        with self.store._lock:
            interrupted = self.store.db.execute("SELECT c.id FROM owner_commands c JOIN content_runs r ON r.command_id=c.id WHERE c.state IN ('RUNNING','VERIFYING','READY','PLANNING','QUEUED')").fetchall()
        for row in interrupted:
            self.store.update_state(row['id'], 'RECEIVED', {'reason':'restart: resume known steps, hold unknown invocations'})
        with self.store._lock:
            development_interrupted = self.store.db.execute("SELECT id FROM owner_commands WHERE state IN ('RUNNING','VERIFYING','READY','PLANNING','QUEUED') AND id NOT IN (SELECT command_id FROM content_runs)").fetchall()
        for row in development_interrupted:
            reason = '서버가 재시작되어 이전 실행 결과를 확인해야 해요. 수정본은 보존했고 자동 중복 실행하지 않았어요.'
            self.store.update_state(row['id'], 'BLOCKED', {'reason':reason})
            for task in self.store.list_tasks():
                if task['command_id'] == row['id'] and task['status'] == 'RUNNING':
                    self.store.update_task(task['task_id'], 'BLOCKED', task['model'], {'reason':reason})
        # Quota stops are recoverable. Preserve the command and move only
        # runs with no started step into a durable wait state; real failures
        # and uncertain receipts remain untouched.
        with self.store._lock:
            quota_rows = self.store.db.execute(
                "SELECT c.id FROM owner_commands c "
                "WHERE c.state='BLOCKED' AND c.result_json LIKE '%daily content invocation cap%' "
                "AND NOT EXISTS (SELECT 1 FROM content_steps s WHERE s.command_id=c.id)"
            ).fetchall()
        for row in quota_rows:
            self.store.update_state(row['id'], 'WAITING_FOR_QUOTA', {
                'reason': '일일 모델 호출 창구가 닫혀 대기 중이에요. 창구가 열리면 자동 재개합니다.',
                'kind': 'content-pipeline',
            })
        self.store.heartbeat("control.web", "READY", "loopback control plane")
        runner_info = self.runner.status()
        self.store.heartbeat("devrunner", "READY" if runner_info.get("ready") else "WAITING_FOR_RUNNER", str(runner_info.get("reason")))
        self._stop = threading.Event()
        self._pulse = threading.Thread(target=self._heartbeat_loop, daemon=True, name='control-heartbeat')
        self._pulse.start()
        self._scheduler = threading.Thread(target=self._collection_loop, daemon=True, name='source-collection-scheduler')
        self._scheduler.start()
        self._runner = threading.Thread(target=self._runner_loop, daemon=True, name="control-mock-runner")
        self._runner.start()

    def close(self) -> None:
        self._stop.set()
        self._pulse.join(timeout=2)
        self._scheduler.join(timeout=2)
        self._runner.join(timeout=2)
        if self._runner.is_alive():
            return
        self.store.close()
        self._instance_lock.close()

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(10):
            self.store.heartbeat('control.web','READY','control process responsive')
            info=self.runner.status()
            self.store.heartbeat('devrunner',str(info['status']),str(info.get('reason','')))

    def _runner_loop(self) -> None:
        while not self._stop.wait(0.5):
            try:
                self._resume_quota_waiters()
                self._resume_runner_waiters()
                for command in self.store.received_commands(20):
                    if command["state"] != "RECEIVED":
                        continue
                    self._process(command)
                self.store.heartbeat("control.web", "READY", "last poll completed")
            except Exception:
                self.store.heartbeat("control.web", "DEGRADED", "runner loop exception; inspect local logs")

    def _resume_runner_waiters(self) -> None:
        if not self.runner.status().get('ready'):
            return
        with self.store._lock:
            rows = self.store.db.execute("SELECT id FROM owner_commands WHERE state='WAITING_FOR_RUNNER' ORDER BY created_at").fetchall()
        for row in rows:
            if self.store.get_command(row['id'])['state']=='WAITING_FOR_RUNNER':
                self.store.update_state(row['id'],'RECEIVED',{'resumedFrom':'WAITING_FOR_RUNNER'})

    def _resume_quota_waiters(self) -> None:
        """Move only quota-paused content runs back to the durable queue."""
        with self.store._lock:
            rows = self.store.db.execute(
                "SELECT id FROM owner_commands WHERE state='WAITING_FOR_QUOTA' ORDER BY created_at"
            ).fetchall()
        for row in rows:
            if self.store.get_command(row['id'])['state'] != 'WAITING_FOR_QUOTA':
                continue
            self.store.update_state(row['id'], 'RECEIVED', {
                'reason': '소유자 요청으로 프로젝트 일일 호출 제한이 제거되어 재개합니다.',
                'resumedFrom': 'WAITING_FOR_QUOTA',
            })

    def _collection_loop(self) -> None:
        while not self._stop.wait(10):
            try:
                result = self.collection.run_if_due()
                if result.get('status') in {'SUCCEEDED', 'BLOCKED', 'UNKNOWN_RECEIPT'}:
                    self.store.heartbeat('source-collection', result['status'], str(result.get('error') or result.get('brief', {}).get('summary') or 'daily source collection checked'))
                else:
                    self.store.heartbeat('source-collection', 'WAITING', str(result.get('reason') or result.get('status') or 'not due'))
            except Exception as exc:
                self.store.heartbeat('source-collection', 'DEGRADED', str(exc)[:400])

    def _process(self, command: dict[str, Any]) -> None:
        self.store.update_state(command["id"], "QUEUED")
        if self.store.is_paused("all"):
            self.store.update_state(command["id"], "PAUSED", {"reason": "all-new-work-paused"})
            return
        self.store.update_state(command["id"], "PLANNING")
        intent = classify_intent(command["text"])
        received = self.store.get_events(command['id'])[0]['payload']
        requested_kind = received.get('requestKind', 'auto')
        # Explicit UI routing never overrides policy-change approval.
        if intent not in ('policy_change', 'operations') and requested_kind != 'auto':
            intent = requested_kind
        command = dict(command)
        command['intent'] = intent
        if intent == 'development':
            command['target_team'] = 'development'
        if command.get('parent_command_id'):
            parent = self.store.get_command(command['parent_command_id'])
            command['context'] = {'stage': received.get('stage', ''),
                                  'originalRequest': parent['text'][:2000],
                                  'previousResult': parent.get('result')}
        # Creating a reviewed draft is an allowed content operation. Publication
        # still goes through the blog gate and the separate auto-publish policy.
        # Policy changes remain owner-approved; a content request must not be
        # silently trapped behind an unrelated draft feature flag.
        approval = intent == 'policy_change'
        plan = self.store.create_plan(command, intent, approval)
        self.store.update_state(command["id"], "READY" if not approval else "WAITING_APPROVAL")
        if approval:
            self.store._event(command["id"], "WAITING_APPROVAL", {"reason": "policy-or-content-scope"})
            return
        if intent == 'operations':
            self.store.update_state(command['id'], 'COMPLETED', handle_operation(self.store,command,bool(self.runner.status().get('ready'))))
            return
        if intent == 'read_only' and any(word in command['text'] for word in ('현재 상태', '현황', '진척도', '어디까지')):
            info = self.runner.status()
            self.store.update_state(command['id'], 'COMPLETED', {'summary': '저장된 업무 '+str(len(self.store.list_commands(100)))+'건을 조회했어요. 실행기는 '+('연결되어 있어요.' if info.get('ready') else '연결 대기 중이에요.')+' 각 안건을 누르면 처리 기록을 볼 수 있어요.', 'modelInvoked': False})
            return
        if intent == 'content_run':
            if not self.runner.status().get('ready'):
                self.store.update_state(command['id'], 'WAITING_FOR_RUNNER', {'reason':'content worker disabled'})
                return
            manual_quota_override = bool((command.get('result') or {}).get('manualQuotaOverride'))
            self.content.run(command, allow_quota_override=manual_quota_override)
            return
        run_id = "run_" + command["id"]
        task_id = "task_" + command["id"]
        runner_info = self.runner.status()
        self.store.add_message({"runId": run_id, "discussionId": "disc_" + command["id"], "taskId": task_id, "sender": "owner", "recipient": command["target_team"], "type": "REQUEST", "body": command["text"], "evidenceRefs": ["command:" + command["id"]], "inReplyTo": None, "idempotencyKey": "owner:" + command["id"]})
        status_body = "접수한 지시를 확인했습니다. 실제 Codex runner로 실행을 시작합니다." if runner_info.get("ready") else "접수한 지시를 확인했습니다. 실제 AI/DevRunner가 연결되지 않아 실행 대기 상태로 보존합니다."
        self.store.add_message({"runId": run_id, "discussionId": "disc_" + command["id"], "taskId": task_id, "sender": command["target_team"], "recipient": "pm", "type": "STATUS", "body": status_body, "evidenceRefs": ["plan:" + plan["planHash"]], "inReplyTo": None, "idempotencyKey": "status:" + command["id"]})
        task = self.store.add_task(command["id"], command["text"], command["target_team"])
        if not runner_info.get("ready"):
            self.store.update_state(command["id"], "WAITING_FOR_RUNNER", {"kind": "gated", "reason": runner_info.get("reason"), "planHash": plan["planHash"]})
            return
        lease = self.store.acquire_task_lease(task["taskId"], "control-service", ttl_seconds=min(7200, self.runner.config.timeout_seconds+120))
        self.store.update_task(task['taskId'], 'RUNNING', 'selected-by-team-route', {'summary':'개발 실행기에 업무를 전달했어요.'}, lease)
        self.store.update_state(command["id"], "RUNNING", {"model": "selected-by-team-route", "planHash": plan["planHash"]})
        try:
            result = self.runner.invoke(command, task)
        except RunnerBlocked as exc:
            self.store.update_task(task["taskId"], "BLOCKED", "BLOCKED", {"reason": str(exc)}, lease)
            self.store.update_state(command["id"], "BLOCKED", {"reason": str(exc), "planHash": plan["planHash"]})
            return
        effective_status = semantic_status(result.status, result.summary)
        self.store.update_task(task["taskId"], effective_status, result.model, {"summary": result.summary, "receiptStatus": result.receipt_status, "durationSeconds": result.duration_seconds, 'inputTokens':result.input_tokens, 'outputTokens':result.output_tokens}, lease)
        self.store.add_message({"runId": task["runId"], "discussionId": "disc_" + command["id"], "taskId": task["taskId"], "sender": command["target_team"], "recipient": "pm", "type": "RESULT", "body": result.summary[:4000], "evidenceRefs": ["task:" + task["taskId"]], "inReplyTo": None, "idempotencyKey": "result:" + command["id"]})
        # A CLI exit alone is not independent QA or a production release.
        state = 'REVIEW_REQUIRED' if effective_status == 'SUCCEEDED' and intent == 'development' else ('COMPLETED' if effective_status == 'SUCCEEDED' else effective_status)
        self.store.update_state(command["id"], state, {"model": result.model, "receiptStatus": result.receipt_status, "planHash": plan["planHash"], "summary": result.summary})


class Handler(BaseHTTPRequestHandler):
    server_version = "AI-Blog-Control/0.1"

    @property
    def service(self) -> ControlService:
        return self.server.service  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _json(self, status: int, value: Any) -> None:
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 10000:
            raise ValidationError("request body too large")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ValidationError("invalid JSON") from exc
        if not isinstance(value, dict):
            raise ValidationError("JSON object required")
        return value

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/login"}:
            raw = WEB_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/health/live":
            self._json(200, {"status": "alive", "service": "control-plane"})
            return
        try:
            if parsed.path == "/control/health":
                self._json(200, compose_health(self.service.store.status(), self.service.runner.status()))
            elif parsed.path == "/control/commands":
                self._json(200, {"commands": self.service.store.list_commands()})
            elif parsed.path.startswith("/control/commands/") and parsed.path.endswith("/events"):
                command_id = parsed.path.split("/")[3]
                self._json(200, {"commandId": command_id, "events": self.service.store.get_events(command_id)})
            elif parsed.path.startswith("/control/commands/"):
                command_id = parsed.path.split("/")[3]
                result = self.service.store.get_command(command_id)
                if result is None:
                    self._json(404, {"error": "command not found"})
                else:
                    self._json(200, {"command": result})
            elif parsed.path == "/control/teams":
                self._json(200, {"teams": self.service.store.teams()})
            elif parsed.path == "/control/orchestration":
                topology = self.service.store.orchestration()
                runner = self.service.runner.status()
                topology["mode"] = "CODEX_CLI" if runner.get("ready") else "FAIL_CLOSED"
                topology["ready"] = bool(runner.get("ready"))
                topology["runner"] = runner.get("status")
                topology["reason"] = runner.get("reason")
                topology["providers"] = provider_status(runner)
                for stage in topology["flow"]:
                    if stage["id"] == "execute":
                        stage["status"] = "READY" if runner.get("ready") else "WAITING_FOR_RUNNER"
                self._json(200, topology)
            elif parsed.path == "/control/runner":
                self._json(200, self.service.runner.status())
            elif parsed.path == "/control/providers":
                self._json(200, {"providers": provider_status(self.service.runner.status())})
            elif parsed.path == "/control/content":
                policy = self.service.store.policy()
                self._json(200, {'runs':self.service.content.artifacts(),
                                 'quarantine':self.service.content.quarantine(),
                                 'mode':'AUTO_PUBLISH' if policy.get('autoPublishEnabled') else 'DRAFT_ONLY',
                                 'automaticPublication':bool(policy.get('autoPublishEnabled'))})
            elif parsed.path == "/control/collection":
                self._json(200, self.service.collection.status())
            elif parsed.path == "/control/tasks":
                self._json(200, {"tasks": self.service.store.list_tasks()})
            elif parsed.path == "/control/messages":
                self._json(200, {"messages": self.service.store.list_messages()})
            elif parsed.path == "/control/usage":
                self._json(200, self.service.store.usage_summary())
            elif parsed.path == "/control/policy":
                self._json(200, self.service.store.policy())
            elif parsed.path == "/control/reports":
                report = self.service.store.daily_report()
                runner = self.service.runner.status()
                report["modelExecution"] = "READY_ALLOWLISTED_ONLY" if runner.get("ready") else "DISABLED_UNTIL_RUNNER_READY"
                report["runner"] = runner.get("status")
                self._json(200, {"status": "LOCAL_READY", "report": report})
            elif parsed.path == "/control/memory":
                self._json(200, {"memories": self.service.store.list_memory()})
            else:
                self._json(404, {"error": "not found"})
        except StoreError as exc:
            self._json(400, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            body = self._body()
            if parsed.path == "/control/commands":
                command = self.service.store.create_command("owner", body)
                self._json(202, {"command": command, "accepted": True, "runner": self.service.runner.status()})
            elif parsed.path.startswith('/control/commands/') and parsed.path.endswith('/follow-up'):
                parent_id = parsed.path.split('/')[3]
                command = self.service.store.create_command('owner', {**body, 'parentCommandId': parent_id})
                self._json(202, {'command': command, 'accepted': True})
            elif parsed.path == "/control/pause":
                scope = body.get("scope")
                self.service.store.set_pause(scope, True, "owner")
                self._json(200, {"scope": scope, "paused": True, "audit": "recorded"})
            elif parsed.path == "/control/resume":
                scope = body.get("scope")
                self.service.store.set_pause(scope, False, "owner")
                self._json(200, {"scope": scope, "paused": False, "audit": "recorded"})
            elif parsed.path == "/control/policy/auto-publish":
                enabled = body.get('enabled')
                if not isinstance(enabled, bool):
                    raise ValidationError('enabled must be boolean')
                policy = self.service.store.set_auto_publish(enabled, 'owner')
                self._json(200, {'policy': policy, 'automaticPublication': enabled, 'audit': 'recorded'})
            elif parsed.path == "/control/collection/run":
                result = self.service.collection.run_if_due(force=bool(body.get('force', False)), trigger='manual')
                self._json(202 if result.get('status') in {'RUNNING', 'WAITING_FOR_RUNNER'} else 200, {'run': result})
            elif parsed.path.startswith('/control/content/') and parsed.path.endswith('/publish'):
                article_id = parsed.path.split('/')[3]
                article = self.service.content.publish_article(article_id, 'owner')
                self._json(200, {'article': article, 'publication': 'PUBLISHED', 'audit': 'recorded'})
            elif parsed.path.startswith("/control/commands/") and parsed.path.endswith("/cancel"):
                command_id = parsed.path.split("/")[3]
                self.service.store.update_state(command_id, "CANCELLED", {"reason": "owner-requested"})
                self._json(200, {"commandId": command_id, "state": "CANCELLED"})
            elif parsed.path.startswith("/control/commands/") and parsed.path.endswith("/approve"):
                command_id = parsed.path.split("/")[3]
                command = self.service.store.get_command(command_id)
                if command is None:
                    self._json(404, {"error": "command not found"})
                    return
                if command["state"] != "WAITING_APPROVAL":
                    self._json(409, {"error": "command is not waiting for approval", "state": command["state"]})
                    return
                self.service.store.update_state(command_id, "RECEIVED", {"approvedBy": "owner", "reason": "owner-approved"})
                self.service.store._event(command_id, "OWNER_APPROVED", {"approvedBy": "owner"})
                self._json(200, {"commandId": command_id, "state": "RECEIVED", "approved": True})
            elif parsed.path.startswith('/control/commands/') and parsed.path.endswith('/quota-override'):
                command_id = parsed.path.split('/')[3]
                command = self.service.store.get_command(command_id)
                if command is None:
                    self._json(404, {'error': 'command not found'})
                    return
                if command['state'] != 'WAITING_FOR_QUOTA':
                    self._json(409, {'error': 'command is not waiting for usage window', 'state': command['state']})
                    return
                with self.service.store._lock:
                    counts = self.service.store.db.execute(
                        "SELECT COUNT(*) AS started, SUM(CASE WHEN receipt_json IS NULL THEN 1 ELSE 0 END) AS uncertain "
                        "FROM content_steps WHERE command_id=?", (command_id,)
                    ).fetchone()
                started = int(counts['started'] or 0)
                uncertain = int(counts['uncertain'] or 0)
                if uncertain:
                    raise ValidationError('manual quota override cannot continue a run with an unknown receipt')
                if started >= MANUAL_QUOTA_OVERRIDE_MAX_CALLS:
                    raise ValidationError('manual quota override run cap reached')
                self.service.store.update_state(command_id, 'RECEIVED', {
                    'manualQuotaOverride': True,
                    'approvedBy': 'owner',
                    'reason': 'owner-approved one-time quota override; confirmed steps preserved and per-run cap remains active',
                })
                self.service.store._event(command_id, 'OWNER_QUOTA_OVERRIDE', {
                    'approvedBy': 'owner',
                    'scope': 'one-content-run',
                    'perRunCap': MANUAL_QUOTA_OVERRIDE_MAX_CALLS,
                    'confirmedStartedSteps': started,
                })
                self._json(200, {'commandId': command_id, 'state': 'RECEIVED', 'override': 'ONE_CONTENT_RUN', 'confirmedStartedSteps': started})
            elif parsed.path.startswith('/control/commands/') and parsed.path.endswith('/retry'):
                command_id=parsed.path.split('/')[3]
                self.service.content.retry_confirmed(command_id)
                self._json(200, {'commandId':command_id,'state':'RECEIVED'})
            elif parsed.path == "/control/memory":
                memory = self.service.store.save_memory(
                    "blog-default",
                    str(body.get("teamId", "")),
                    str(body.get("title", "")),
                    str(body.get("body", "")),
                    body.get("sourceRefs", []),
                    body.get("taskId"),
                )
                self._json(201, {"memory": memory})
            else:
                self._json(404, {"error": "not found"})
        except ConflictError as exc:
            self._json(409, {"error": str(exc)})
        except (StoreError, PublishGateError, ValueError, RunnerBlocked) as exc:
            self._json(400, {"error": str(exc)})


class ControlHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], service: ControlService):
        self.service = service
        super().__init__(address, Handler)


def serve(db_path: str | Path, host: str = "127.0.0.1", port: int = 8731) -> ControlHTTPServer:
    service = ControlService(db_path)
    server = ControlHTTPServer((host, port), service)
    return server
