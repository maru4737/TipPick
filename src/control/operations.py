"""Deterministic owner operations: do not ask an isolated writer to edit live state."""
import re


def operation_kind(text):
    compact=re.sub(r'\s+', '', text.lower())
    if any(w in compact for w in ('주제로','내용으로','글작성','글을작성','글로써','글을써','콘텐츠작성','콘텐츠를만들','글을만들')):
        return None
    if '기능' in compact and not any(w in compact for w in ('작업','안건')):
        return None
    if any(w in compact for w in ('코드','버그','기능','프로세스')) and any(w in compact for w in ('수정','고쳐','구현')):
        return None
    if any(w in compact for w in ('작업','안건','대기')) and any(w in compact for w in ('다시실행','재실행','재개','다시돌려')):
        return 'resume'
    if any(w in compact for w in ('왜멈','왜작업안','왜안해','왜안하','진행안되는이유','중단이유')):
        return 'diagnose'
    return None


def handle_operation(store, command, runner_ready):
    mode=operation_kind(command['text'])
    rows=[c for c in store.list_commands(100) if c['id']!=command['id'] and c['state'] in
          ('BLOCKED','FAILED','TIMEOUT','WAITING_FOR_RUNNER','WAITING_APPROVAL','REVIEW_REQUIRED','PAUSED')]
    # A linked question diagnoses that parent, not an arbitrary recent topic.
    if command.get('parent_command_id'):
        rows=[c for c in rows if c['id']==command['parent_command_id']]
    resumed=[]
    if mode=='resume' and runner_ready:
        for item in rows:
            if len(resumed)>=5:
                break
            if item['state']!='WAITING_FOR_RUNNER':
                continue
            with store._lock:
                started=store.db.execute("SELECT 1 FROM tasks WHERE command_id=? AND status<>'WAITING_FOR_RUNNER'",(item['id'],)).fetchone()
                content=store.db.execute('SELECT 1 FROM content_steps WHERE command_id=?',(item['id'],)).fetchone()
            if started or content:
                continue
            store.update_state(item['id'],'RECEIVED',{'reason':'소유자의 재개 요청으로 아직 호출하지 않은 작업을 다시 접수했어요.','requestedByCommand':command['id']})
            resumed.append(item['id'])
    lines=[]
    for item in rows[:5]:
        result=item.get('result') or {}
        reason=str(result.get('reason') or result.get('summary') or item['state'])
        if 'bwrap' in reason or 'Operation not permitted' in reason:
            reason='개발 실행 환경 오류: 샌드박스가 로컬 명령을 실행하지 못했어요. 팀 지시나 자료를 추가해도 해결되지 않는 오류입니다.'
        elif item['state']=='REVIEW_REQUIRED':
            reason='수정본은 생성됐지만 독립 검수·운영 반영 자동화가 아직 없어 여기서 대기 중이에요.'
        lines.append('• '+item['text'].strip()[:100]+'\n  '+reason[:350])
    summary='최근 작업의 저장된 실제 중단 사유입니다.\n'+'\n'.join(lines) if lines else '현재 확인이 필요한 작업 기록이 없어요.'
    if mode=='resume':
        summary=('아직 모델을 호출하지 않은 작업 '+str(len(resumed))+'건을 재접수했어요. 완료·미확정 호출은 중복 실행하지 않았어요.\n'+summary)
        if not runner_ready:
            summary+='\n현재 실행기가 연결되지 않아 재접수는 보류했어요.'
    return {'summary':summary,'modelInvoked':False,'resumedCommandIds':resumed,'relatedCommandIds':[r['id'] for r in rows[:5]]}
