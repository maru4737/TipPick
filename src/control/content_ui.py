"""Live content evidence and readable mobile previews; no fabricated progress."""


def extend_content_ui(page: str) -> str:
    page = page.replace('</style>', '.content-run,.activity-panel,details,summary{overflow-wrap:anywhere;min-width:0}.content-run small{display:inline-block;max-width:100%}</style>',1)
    page = page.replace("const pending=c.commands.find(x=>x.state==='WAITING_APPROVAL'||x.state==='WAITING_FOR_RUNNER');",
        "const pending=c.commands[0]&&['WAITING_APPROVAL','WAITING_FOR_RUNNER'].includes(c.commands[0].state)?c.commands[0]:null;")
    page = page.replace('콘텐츠·정책 변경은 승인 대기 상태를 유지합니다.', '콘텐츠 초안과 공개 발행·정책 변경은 별도로 처리합니다.')
    page = page.replace('function updateActivity(s,c,o,r)', 'function updateActivity(s,c,t,m,u,p,o,r)')
    page = page.replace("const active=c.commands.find(x=>liveStates.has(x.state)||x.state==='WAITING_APPROVAL'||x.state==='WAITING_FOR_RUNNER');",
        "const active=c.commands.find(x=>x.state==='RUNNING'||x.state==='VERIFYING')||c.commands.find(x=>liveStates.has(x.state))||c.commands[0];")
    page = page.replace("const cls=i<current?'done':i===current?'active':'pending';",
        "const cls=i<current?'done':i===current?(liveStates.has(state)?'active':'waiting'):'pending';")
    page = page.replace('개발·검수 지시는 바로 실행됩니다. 콘텐츠 발행·정책 변경은 안전상 승인 대기됩니다.',
        '콘텐츠 제작을 지시하면 팀별 작성·검수 후 초안으로 저장합니다. 정책 변경과 공개 발행은 별도로 처리합니다.')
    page = page.replace('<button class="tab" data-tab="teams">', '<button class="tab" data-tab="content">콘텐츠 결과</button><button class="tab" data-tab="teams">',1)
    page = page.replace('<section id="teams"', '<section id="content" class="tab-panel" hidden><h2>콘텐츠 제작 결과</h2><p class="muted">실제 팀 호출·검수 기록과 저장된 초안입니다. 미완료와 텍스트 전용 검수도 구분해서 표시합니다.</p><div id="content-runs"></div></section><section id="teams"',1)
    page = page.replace('</style>', '''.content-run{margin:16px 0}.team-stages{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.team-stage{border:1px solid #64748b;padding:8px;border-radius:8px;font-size:14px}.team-stage.running{border-color:#22d3ee;animation:pulse 1.8s infinite}.team-stage.blocked{border-color:#fb7185}.draft-body{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9;font-size:17px;max-width:75ch}.pipeline-step.waiting{border-color:#fbbf24}details{margin:12px 0}summary{cursor:pointer;min-height:44px} @media(prefers-reduced-motion:reduce){.team-stage.running{animation:none}}</style>''',1)
    script = r'''
const TEAM_NAMES={'pm':'PM','architecture':'설계','research':'리서치','content':'작성','qa-security':'독립 QA','development':'개발 검토','design':'디자인','image-qa':'이미지 QA','infrastructure':'운영 검토','publishing-analytics':'발행 준비'};
async function retryContent(id){try{await api('/control/commands/'+encodeURIComponent(id)+'/retry',{method:'POST',body:'{}'});await loadContent();await load()}catch(e){$('control-result').textContent='재시도 보류: '+e.message}}
const STEP_NAMES={'RUNNING':'실행 중','SUCCEEDED':'완료','BLOCKED':'확인 필요','UNKNOWN_RECEIPT':'실행 결과 확인 필요','PENDING':'대기'};
async function loadContent(){try{const data=await api('/control/content');const box=$('content-runs');const opened=new Set([...box.querySelectorAll('details[open]')].map(e=>e.dataset.key));box.innerHTML=data.runs.map(run=>{
const steps=run.steps.slice().reverse();const draft=run.draft;const sum=steps.reduce((a,s)=>a+(s.receipt?.input_tokens||0)+(s.receipt?.output_tokens||0),0);
const latest=new Map();steps.filter(s=>!s.step.includes(':attempt:')).forEach(s=>latest.set(s.team,s));
const stages=Object.keys(TEAM_NAMES).map(team=>{const s=latest.get(team)||{team,state:'PENDING'};return '<div class="team-stage '+(s.state==='RUNNING'?'running':s.state==='BLOCKED'?'blocked':'')+'">'+esc(TEAM_NAMES[team])+' · '+esc(STEP_NAMES[s.state]||s.state)+'</div>'}).join('');
const results=steps.map(s=>'<details data-key="'+esc(run.command_id+s.step)+'"><summary>'+esc(TEAM_NAMES[s.team]||s.team)+' · '+esc(s.step)+' · '+esc(STEP_NAMES[s.state]||s.state)+'</summary><div>'+esc(s.result?.summary||s.result?.error||'결과를 기다리는 중')+'</div><pre>'+esc(JSON.stringify(s.result?.findings||[],null,2))+'</pre><small>'+esc(s.receipt?`${s.receipt.model} · 입력 ${s.receipt.input_tokens} / 출력 ${s.receipt.output_tokens} 토큰 · ${s.receipt.seconds}초`:'사용량 미확정')+'</small></details>').join('');
return '<article class="card content-run"><h2>'+esc(draft?.title||'콘텐츠 제작')+'</h2><div>'+tag(run.article_id&&run.state==='SUCCEEDED'?'검수된 초안 저장됨':run.state==='BLOCKED'?'중단 · 원인 확인':run.state)+tag('구독 '+sum.toLocaleString()+' 토큰')+'</div><p class="bad">'+esc(run.commandResult?.reason||'')+'</p>'+(run.state==='BLOCKED'?'<button onclick="retryContent(\''+esc(run.command_id)+'\')">확인된 실패 단계 재시도</button>':'')+'<small class="muted">'+esc(run.command_id)+'</small><div class="team-stages">'+stages+'</div>'+results+(draft?'<details data-key="'+esc(run.command_id)+'"><summary>본문 읽기</summary><div class="draft-body">'+esc(draft.body_markdown)+'</div><p>공식 출처: <a rel="noopener" target="_blank" href="'+esc(run.source.url)+'">'+esc(run.source.url)+'</a></p></details>':'')+'</article>';
}).join('')||'<p>아직 제작한 콘텐츠가 없습니다. 상단에서 콘텐츠 제작을 지시하세요.</p>';box.querySelectorAll('details').forEach(d=>{if(opened.has(d.dataset.key))d.open=true});}catch(e){$('content-runs').textContent='콘텐츠 조회 실패: '+e.message}}
setInterval(loadContent,5000);loadContent();
'''
    return page.replace('</script>', script+'</script>',1)
