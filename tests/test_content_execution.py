import json
import tempfile
import unittest
from pathlib import Path

from src.content.orchestrator import ContentOrchestrator, STEPS, article_category, validate_claim_review, validate_draft
from src.content.worker import parse_events
from src.control.runner import RunnerBlocked, route_for_team
from src.control.store import ControlStore, utc_now
from src.blog.store import BlogStore

URL='https://docs.python.org/3/tutorial/venv.html'
SOURCE={'url':URL,'publisher':'Python Software Foundation','text':'Test source fixture','sha256':'fixture'}
DRAFT={'verdict':'PASS','title':'테스트용 가상환경 글','summary':'fixture summary',
       'body_markdown':'가상환경은 프로젝트의 패키지를 분리합니다.\n\n'*40,
       'claims':[{'text':f'fixture claim {i}','source_url':URL} for i in range(3)]}


class FakeWorker:
    def __init__(self, fail=None):
        self.calls=[]
        self.fail=fail

    def invoke(self,team,instruction,context):
        self.calls.append(team)
        if team==self.fail:
            raise RunnerBlocked('UNKNOWN_USAGE fixture interruption')
        result=DRAFT if team=='content' else {'verdict':'PASS','summary':'fixture review','findings':[]}
        if team=='qa-security':
            result={**result,'claim_reviews':[{'index':i,'verdict':'SUPPORTED','source_quote':SOURCE['text']} for i in range(3)]}
        if team=='design':
            result={**result,'media_required':True,'media_reason':'두 이미지가 필요합니다.'}
        if team=='image-qa':
            assets=[item.get('sha256') for item in context.get('draft',{}).get('image_assets',[]) if item.get('sha256')]
            result={**result,'media_verdict':'IMAGE_APPROVED' if len(assets) >= 2 else 'TEXT_ONLY_EXCEPTION',
                    'media_reason':'독립 이미지 검수 완료', 'assetSha256s':assets}
        return result,{'model':route_for_team(team)[0],'input_tokens':100,'output_tokens':10,'seconds':0.01}


class ContentExecutionTests(unittest.TestCase):
    def test_low_risk_draft_can_omit_source_and_claims(self):
        draft = {**DRAFT, 'claims': []}
        validate_draft(draft, {})
        validate_claim_review({'claim_reviews': []}, draft, {})

    def test_low_risk_no_claims_does_not_block_on_unbound_qa_reviews(self):
        draft = {**DRAFT, 'claims': []}
        review = {
            'claim_reviews': [
                {'index': i, 'verdict': 'UNSUPPORTED'}
                for i in range(16)
            ]
        }
        # Some QA workers inspect prose sentences when the writer correctly
        # returns no source-backed claims. Those reviews are not claim records
        # and must not turn an otherwise valid low-risk draft into a block.
        validate_claim_review(review, draft, {})

    def test_low_risk_claims_do_not_need_selected_source_match(self):
        draft = {**DRAFT, 'claims': [
            {'text': '일상 팁', 'source_url': 'https://example.com/unrelated-reference'},
        ]}
        validate_draft(draft, SOURCE)
        validate_claim_review({'claim_reviews': [
            {'index': 0, 'verdict': 'UNSUPPORTED', 'source_quote': ''},
        ]}, draft, SOURCE)

    def test_source_optional_draft_is_saved_without_fake_source_text(self):
        blog = BlogStore(self.path/'optional-source-blog.sqlite3')
        try:
            article = blog.save_reviewed_draft(
                'life-no-source', {**DRAFT, 'claims': []}, {}, self.command['id'], category='life'
            )
            revision = blog.db.execute(
                'SELECT body_markdown FROM revisions WHERE id=?', (article['current_revision_id'],)
            ).fetchone()
            self.assertNotIn('출처:', revision['body_markdown'])
        finally:
            blog.close()

    def test_unusable_topic_switches_once_and_restarts_on_new_source_boundary(self):
        class UnusableTopic(FakeWorker):
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'pm' and not context['source'].get('topic_switch_round'):
                    return {
                        'verdict': 'FIX_REQUIRED',
                        'summary': '현재 주제는 검수에 사용할 수 없어 대체 주제가 필요합니다.',
                        'alternate_topic': '주방 정리 실천 팁',
                    }, receipt
                return result, receipt

        calls = []
        def fetch(request):
            calls.append(request)
            return dict(SOURCE, sha256=f'fixture-topic-{len(calls)}')

        worker = UnusableTopic()
        pipe = ContentOrchestrator(self.store, worker, self.path/'blog.sqlite3', fetch)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'], 'SUCCEEDED')
        self.assertEqual(len(calls), 2)
        self.assertIn('주제:', calls[1])
        self.assertEqual(worker.calls.count('pm'), 2)
        self.assertEqual(self.store.db.execute(
            "SELECT COUNT(*) FROM command_events WHERE command_id=? AND type='TOPIC_SWITCHED'",
            (self.command['id'],),
        ).fetchone()[0], 1)

    def test_article_category_defaults_to_life_and_preserves_explicit_pc(self):
        self.assertEqual(article_category("냉장고 식품 보관 생활 팁을 만들어줘"), "life")
        self.assertEqual(article_category("컴퓨터·개발 내용은 넣지 말고 냉장고 식품 보관 생활 팁을 만들어줘"), "life")
        self.assertEqual(article_category("파이썬 초보자용 PC 팁을 만들어줘"), "pc")

    def test_claim_review_accepts_supported_comma_fragments_in_different_order(self):
        source = dict(SOURCE, text='앱의 작동 원리와 주요 기능, 안전 도구, 청소년 계정 및 부모를 위한 리소스')
        draft = dict(DRAFT, claims=[{'text': f'claim {i}', 'source_url': URL} for i in range(3)])
        review = {
            'claim_reviews': [
                {'index': 0, 'verdict': 'SUPPORTED', 'source_quote': '앱의 작동 원리, 주요 기능'},
                {'index': 1, 'verdict': 'SUPPORTED', 'source_quote': '안전 도구'},
                {'index': 2, 'verdict': 'SUPPORTED', 'source_quote': '부모를 위한 리소스, 청소년 계정'},
            ]
        }
        validate_claim_review(review, draft, source)

    def test_claim_review_keeps_code_punctuation_inside_parentheses(self):
        source = dict(SOURCE, text="specify\n(',',\n':')\nto eliminate whitespace")
        draft = dict(DRAFT, claims=[{'text': 'claim', 'source_url': URL}])
        review = {'claim_reviews': [{
            'index': 0,
            'verdict': 'SUPPORTED',
            'source_quote': "specify (',', ':') to eliminate whitespace",
        }]}
        validate_claim_review(review, draft, source)

    def test_claim_review_splits_code_examples_and_ignores_editor_brackets(self):
        source = dict(SOURCE, text="p.iterdir()\nx.is_dir()\nlist(p.glob('**/*.py'))\nq.exists()\nq.is_dir()\nwith q.open() as f:\ndouble dots ('..') are not collapsed")
        draft = dict(DRAFT, claims=[{'text': f'claim {i}', 'source_url': URL} for i in range(2)])
        review = {'claim_reviews': [
            {'index': 0, 'verdict': 'SUPPORTED', 'source_quote': "p.iterdir() ... x.is_dir(); list(p.glob('**/*.py')); q.exists(); q.is_dir(); with q.open() as f:"},
            {'index': 1, 'verdict': 'SUPPORTED', 'source_quote': "double dots ('..') ... are not [collapsed]."},
        ]}
        validate_claim_review(review, draft, source)

    def test_missing_sources_do_not_block_low_risk_replanning(self):
        class NeedsSources(FakeWorker):
            asked=False
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='research' and not self.asked:
                    self.asked=True
                    return {'verdict':'FIX_REQUIRED','summary':'자료 보완 필요','needs_sources':True,'research_query':'가상환경 패키지 분리'},receipt
                return result,receipt
        calls=[]
        def fetch(request):
            calls.append(request)
            return dict(SOURCE)
        worker=NeedsSources()
        pipe=ContentOrchestrator(self.store,worker,self.path/'blog.sqlite3',fetch)
        pipe.run(self.command)
        self.assertEqual(len(calls),1)
        self.assertEqual(worker.calls.count('pm'),1)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')
        optional_step=self.store.db.execute(
            "SELECT task_id,state FROM content_steps WHERE command_id=? AND step='research'",
            (self.command['id'],),
        ).fetchone()
        task=self.store.db.execute('SELECT status FROM tasks WHERE task_id=?',(optional_step['task_id'],)).fetchone()
        self.assertEqual(optional_step['state'],'SUCCEEDED')
        self.assertEqual(task['status'],'SUCCEEDED')

    def test_missing_source_never_loops_or_waits_for_owner(self):
        class AlwaysNeeds(FakeWorker):
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='pm':
                    result={'verdict':'FIX_REQUIRED','summary':'자료 부족','needs_sources':True,'research_query':'가상환경 근거'}
                return result,receipt
        calls=[]
        def fetch(request):
            calls.append(request);return dict(SOURCE)
        worker=AlwaysNeeds()
        pipe=ContentOrchestrator(self.store,worker,self.path/'blog.sqlite3',fetch)
        pipe.run(self.command)
        self.assertEqual(len(calls),1)
        self.assertEqual(worker.calls,[s[0] for s in STEPS]+['qa-security'])
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')

    def test_pm_source_mismatch_is_recorded_as_optional_source(self):
        class Mismatch(FakeWorker):
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='pm' and self.calls.count('pm') == 1:
                    return {'verdict':'FIX_REQUIRED','summary':'검색 자료가 주제와 맞지 않아요.','findings':['source mismatch']},receipt
                return result,receipt
        calls=[]
        def fetch(request):
            calls.append(request)
            return dict(SOURCE, sha256=f'fixture-{len(calls)}')
        worker=Mismatch()
        pipe=ContentOrchestrator(self.store,worker,self.path/'blog.sqlite3',fetch)
        pipe.run(self.command)
        self.assertEqual(len(calls),1)
        self.assertEqual(worker.calls.count('pm'),1)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')

    def test_publishing_feedback_runs_writer_fix_and_final_recheck(self):
        class PublishingReject(FakeWorker):
            def __init__(self):
                super().__init__()
                self.publishing_calls=0
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='publishing-analytics':
                    self.publishing_calls += 1
                    if self.publishing_calls == 1:
                        return {'verdict':'FIX_REQUIRED','summary':'표현 수정 필요','findings':['수정 후 재검수']},receipt
                return result,receipt
        worker=PublishingReject()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')
        self.assertEqual(worker.publishing_calls,2)
        steps=[row['step'] for row in pipe.artifacts()[0]['steps']]
        self.assertIn('content-fix:publishing-analytics',steps)
        self.assertIn('publishing-analytics-recheck',steps)

    def test_detail_gap_is_handed_to_architecture_and_writer(self):
        class NeedsDetail(FakeWorker):
            def __init__(self):
                super().__init__()
                self.content_calls=0

            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='content':
                    self.content_calls += 1
                    if self.content_calls == 1:
                        return {'verdict':'FIX_REQUIRED','summary':'상세 설명이 부족해요.',
                                'missing_facts':['적용 범위와 단계별 주의사항']},receipt
                return result,receipt

        worker=NeedsDetail()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')
        handoffs=self.store.db.execute(
            "SELECT type,sender,recipient FROM team_messages WHERE run_id=? AND type='HANDOFF' ORDER BY created_at",
            ('run_'+self.command['id'],),
        ).fetchall()
        self.assertEqual([(row['sender'],row['recipient']) for row in handoffs],
                         [('content','architecture'),('architecture','content')])
        events=self.store.db.execute(
            "SELECT type FROM command_events WHERE command_id=? AND type LIKE 'TEAM_HANDOFF%' ORDER BY seq",
            (self.command['id'],),
        ).fetchall()
        self.assertEqual([row['type'] for row in events],['TEAM_HANDOFF','TEAM_HANDOFF_RESOLVED',
                                                          'TEAM_HANDOFF','TEAM_HANDOFF_RESOLVED'])
        self.assertEqual(worker.content_calls,2)

    def test_hard_publication_gate_is_not_silently_handed_off(self):
        class RightsReject(FakeWorker):
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='publishing-analytics':
                    return {'verdict':'FIX_REQUIRED','summary':'공개 권한과 라이선스가 미확인입니다.'},receipt
                return result,receipt

        worker=RightsReject()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'BLOCKED')
        self.assertEqual(self.store.db.execute(
            "SELECT COUNT(*) FROM team_messages WHERE run_id=? AND type='HANDOFF'",
            ('run_'+self.command['id'],),
        ).fetchone()[0],0)
        self.assertEqual(self.store.db.execute(
            "SELECT COUNT(*) FROM command_events WHERE command_id=? AND type='TEAM_HANDOFF'",
            (self.command['id'],),
        ).fetchone()[0],0)

    def test_confirmed_blocked_detail_is_handed_off(self):
        class BlockedDetail(FakeWorker):
            def __init__(self):
                super().__init__()
                self.content_calls=0

            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='content':
                    self.content_calls += 1
                    if self.content_calls == 1:
                        return {'verdict':'BLOCKED','summary':'상세 설명 확인 필요'},receipt
                return result,receipt

        worker=BlockedDetail()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')
        self.assertEqual(self.store.db.execute(
            "SELECT COUNT(*) FROM team_messages WHERE run_id=? AND type='HANDOFF'",
            ('run_'+self.command['id'],),
        ).fetchone()[0],2)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)
        self.store=ControlStore(self.path/'control.sqlite3')
        self.command=self.store.create_command('owner',{'clientRequestId':'draft-e2e','targetTeam':'content','text':'콘텐츠 초안 제작'})

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def pipeline(self,worker):
        return ContentOrchestrator(self.store,worker,self.path/'blog.sqlite3',lambda text:SOURCE)

    def test_ten_teams_save_reviewed_draft_and_receipts_without_publication(self):
        worker=FakeWorker()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(worker.calls,[s[0] for s in STEPS]+['qa-security'])
        result=self.store.get_command(self.command['id'])
        self.assertEqual(result['state'],'SUCCEEDED')
        blog=BlogStore(self.path/'blog.sqlite3')
        self.assertEqual(blog.article(result['result']['articleId'])['status'],'DRAFT')
        self.assertEqual(blog.published(),[])
        self.assertEqual(len(pipe.artifacts()[0]['steps']),11)
        self.assertEqual(self.store.db.execute("SELECT SUM(input_tokens) FROM usage_ledger WHERE status='CONFIRMED'").fetchone()[0],1100)
        pipe.run(self.command)
        self.assertEqual(len(worker.calls),11,'no duplicate calls or draft after resume')
        blog.close()

    def test_daily_call_count_does_not_block_new_content(self):
        worker=FakeWorker()
        pipe=self.pipeline(worker)
        now=utc_now()
        with self.store._lock, self.store.db:
            for i in range(40):
                self.store.db.execute(
                    'INSERT INTO content_steps VALUES(?,?,?,?,?,?,?,?)',
                    (f'quota-{i}', 'pm', 'pm', f'task-quota-{i}', 'SUCCEEDED', '{}',
                     '{"model":"gpt-5.6-terra","input_tokens":1,"output_tokens":1}', now),
                )
        pipe.run(self.command)
        result=self.store.get_command(self.command['id'])
        self.assertEqual(result['state'],'SUCCEEDED', result)
        self.assertEqual(len(worker.calls),11)

    def test_auto_publish_runs_only_after_reviewed_draft_is_saved(self):
        self.store.set_auto_publish(True)
        worker=FakeWorker()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        result=self.store.get_command(self.command['id'])
        self.assertEqual(result['state'],'SUCCEEDED')
        self.assertEqual(result['result']['publication'],'PUBLISHED')
        blog=BlogStore(self.path/'blog.sqlite3')
        self.assertEqual(len(blog.published()),1)
        blog.close()

    def test_operations_gets_persisted_check_summary_and_draft_only_contract(self):
        class Inspect(FakeWorker):
            captured=None
            def invoke(self,team,instruction,context):
                if team=='infrastructure':
                    self.captured=context
                return super().invoke(team,instruction,context)
        worker=Inspect()
        self.pipeline(worker).run(self.command)
        self.assertFalse(worker.captured['workflowContract']['publicPublication'])
        self.assertIn('qa-security',[c['team'] for c in worker.captured['completedChecks']])
        self.assertEqual(len(worker.captured['completedChecks']),8)

    def test_uncertain_call_blocks_retry_and_downstream_teams(self):
        worker=FakeWorker(fail='research')
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'BLOCKED')
        self.assertNotIn('content',worker.calls)
        quarantine=pipe.quarantine()
        self.assertEqual(len(quarantine),1)
        self.assertEqual(quarantine[0]['state'],'QUARANTINED')
        self.assertEqual(quarantine[0]['original_state'],'BLOCKED')
        self.assertEqual(quarantine[0]['receipt_status'],'UNKNOWN')
        pipe.run(self.command)
        self.assertEqual(len(worker.calls),3)
        self.assertIsNone(pipe.artifacts()[0]['article_id'])

    def test_unreconciled_receipt_is_preserved_and_quarantined(self):
        class InvalidResult(FakeWorker):
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'pm':
                    return {'verdict': 'NOT_A_VALID_VERDICT', 'summary': 'provider result malformed'}, receipt
                return result, receipt

        worker = InvalidResult()
        pipe = self.pipeline(worker)
        pipe.run(self.command)
        row = self.store.db.execute(
            "SELECT receipt_json FROM content_steps WHERE command_id=? AND step='pm'",
            (self.command['id'],),
        ).fetchone()
        saved = json.loads(row['receipt_json'])
        self.assertEqual(saved['receiptStatus'], 'UNRECONCILED')
        self.assertEqual(len(pipe.quarantine()), 1)
        self.assertEqual(pipe.quarantine()[0]['receipt_status'], 'UNRECONCILED')
        with self.assertRaises(ValueError):
            pipe.retry_confirmed(self.command['id'])

    def test_source_mismatch_does_not_block_low_risk_completion(self):
        wrong={**DRAFT,'claims':[{'text':'x','source_url':'https://example.org'}]*3}
        validate_draft(wrong,SOURCE)

    def test_partial_article_cannot_be_reused_as_reviewed(self):
        from src.blog.store import PublishGateError
        blog=BlogStore(self.path/'blog.sqlite3')
        blog.create_draft('partial','pc',DRAFT['title'],DRAFT['summary'],DRAFT['body_markdown'])
        with self.assertRaises(PublishGateError):
            blog.save_reviewed_draft('partial',DRAFT,SOURCE,'cmd-partial')
        blog.close()

    def test_unknown_usage_isolated_per_command(self):
        worker=FakeWorker(fail='research')
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        other=self.store.create_command('owner',{'clientRequestId':'after-unknown','targetTeam':'content','text':'다른 콘텐츠 초안'})
        independent_worker=FakeWorker()
        self.pipeline(independent_worker).run(other)
        self.assertEqual(len(independent_worker.calls),len(STEPS)+1)
        self.assertEqual(self.store.get_command(other['id'])['state'],'SUCCEEDED')
        self.assertEqual(len(worker.calls),3)
        self.assertEqual(len(pipe.quarantine()),1)
        with self.assertRaises(ValueError):
            pipe.retry_confirmed(self.command['id'])

    def test_confirmed_retry_preserves_evidence_and_skips_prior_successes(self):
        class Once(FakeWorker):
            blocked=False
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='research' and not self.blocked:
                    self.blocked=True
                    result={'verdict':'BLOCKED','summary':'fixture role mismatch'}
                return result,receipt
        worker=Once()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        pipe.retry_confirmed(self.command['id'])
        pipe.run(self.store.get_command(self.command['id']))
        self.assertEqual(worker.calls.count('pm'),1)
        self.assertEqual(worker.calls.count('research'),2)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'SUCCEEDED')
        self.assertEqual(len(pipe.artifacts()[0]['steps']),12)

    def test_claim_evidence_and_media_gate_cannot_be_omitted(self):
        from src.content.orchestrator import validate_claim_review
        with self.assertRaises(RunnerBlocked):
            validate_claim_review({'verdict':'PASS'},DRAFT,SOURCE)
        class MissingMedia(FakeWorker):
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='image-qa':
                    result={'verdict':'PASS','summary':'no structured evidence'}
                return result,receipt
        pipe=self.pipeline(MissingMedia())
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'BLOCKED')
        self.assertIsNone(pipe.artifacts()[0]['article_id'])

    def test_source_evidence_is_optional_for_low_risk_but_kept_for_high_risk(self):
        from src.content.orchestrator import validate_claim_review
        draft={'claims':[{'text':'one'}]}
        source={'text':'Use venv . Create a virtual environment.\nActivate it.'}
        review={'claim_reviews':[{'index':0,'verdict':'SUPPORTED','source_quote':'Use venv. ... Activate it.'}]}
        validate_claim_review(review,draft,source)
        review['claim_reviews'][0]['source_quote']='Use venv. ... Invented evidence.'
        validate_claim_review(review,draft,source)
        high_risk={'title':'의료 안전 안내','summary':'안전 정보','body_markdown':'의료 안전 내용을 확인하세요.','claims':[{'text':'claim'}]}
        with self.assertRaises(RunnerBlocked):
            validate_claim_review(review,high_risk,source)

    def test_validator_fix_allows_one_additional_audited_revalidation_without_model_calls(self):
        pipe=self.pipeline(FakeWorker())
        pipe.run(self.command)
        reason={'reason':'independent claim evidence missing or not in source'}
        self.store.update_state(self.command['id'],'BLOCKED',reason)
        pipe.retry_confirmed(self.command['id'])
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'RECEIVED')
        self.store.update_state(self.command['id'],'BLOCKED',reason)
        pipe.retry_confirmed(self.command['id'])
        events=self.store.db.execute("SELECT type FROM command_events WHERE command_id=? AND type LIKE 'CONTENT_REVALIDATE%'",(self.command['id'],)).fetchall()
        self.assertEqual([row['type'] for row in events],['CONTENT_REVALIDATE','CONTENT_REVALIDATE_V2'])
        self.store.update_state(self.command['id'],'BLOCKED',reason)
        with self.assertRaises(ValueError):
            pipe.retry_confirmed(self.command['id'])

    def test_optional_claim_review_fix_allows_confirmed_revalidation(self):
        pipe=self.pipeline(FakeWorker())
        self.store.update_state(self.command['id'],'BLOCKED',{'reason':'independent QA omitted claim reviews'})
        pipe.retry_confirmed(self.command['id'])
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'RECEIVED')

    def test_media_legacy_fields_require_explicit_unambiguous_values(self):
        from src.content.orchestrator import validate_media_review
        with self.assertRaises(RunnerBlocked):
            validate_media_review({'verdict':'PASS','findings':['media_verdict=TEXT_ONLY_EXCEPTION','media_reason=code steps suffice']})
        for result in [
            {'verdict':'PASS','findings':['looks fine']},
            {'verdict':'PASS','media_verdict':'IMAGE_REQUIRED','findings':['media_verdict=TEXT_ONLY_EXCEPTION','media_reason=code']},
            {'verdict':'PASS','findings':['media_verdict=TEXT_ONLY_EXCEPTION','media_verdict=IMAGE_REQUIRED','media_reason=code']},
        ]:
            with self.assertRaises(RunnerBlocked):
                validate_media_review(result)

    def test_text_only_exception_cannot_pass_blog_media_gate(self):
        from src.content.orchestrator import validate_media_review
        with self.assertRaises(RunnerBlocked):
            validate_media_review({
                'verdict': 'PASS',
                'media_verdict': 'TEXT_ONLY_EXCEPTION',
                'media_reason': '본문만으로 충분',
            }, {'title': '공부 3분', 'body_markdown': '본문'})

    def test_media_gate_requires_two_current_image_assets(self):
        from src.content.orchestrator import validate_media_review
        draft = {'image_assets': [{'sha256': 'image-1'}, {'sha256': 'image-2'}]}
        validate_media_review({'verdict': 'PASS', 'media_verdict': 'IMAGE_APPROVED',
                               'media_reason': '두 이미지 모두 확인',
                               'assetSha256s': ['image-1', 'image-2']}, draft)
        with self.assertRaises(RunnerBlocked):
            validate_media_review({'verdict': 'PASS', 'media_verdict': 'IMAGE_APPROVED',
                                   'media_reason': '한 장만 확인', 'assetSha256s': ['image-1']}, draft)

    def test_validation_resume_preserves_receipts_and_has_separate_one_time_cap(self):
        worker=FakeWorker()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.store.update_state(self.command['id'],'BLOCKED',{'reason':'independent media gate did not approve text-only exception'})
        pipe.retry_confirmed(self.command['id'])
        pipe.run(self.store.get_command(self.command['id']))
        self.assertEqual(len(worker.calls),11)
        self.store.update_state(self.command['id'],'BLOCKED',{'reason':'independent media gate did not approve text-only exception'})
        with self.assertRaises(ValueError):
            pipe.retry_confirmed(self.command['id'])

    def test_confirmed_failure_cannot_hide_uncertain_running_step(self):
        worker=FakeWorker()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        with self.store.db:
            self.store.db.execute("UPDATE content_steps SET state='BLOCKED' WHERE command_id=? AND step='research'",(self.command['id'],))
            self.store.db.execute("UPDATE content_steps SET state='RUNNING',receipt_json=NULL WHERE command_id=? AND step='content'",(self.command['id'],))
        self.store.update_state(self.command['id'],'BLOCKED',{'reason':'fixture'})
        with self.assertRaises(ValueError):
            pipe.retry_confirmed(self.command['id'])
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'BLOCKED')

    def test_retry_does_not_archive_already_corrected_review(self):
        pipe=self.pipeline(FakeWorker())
        pipe.run(self.command)
        with self.store.db:
            self.store.db.execute("INSERT INTO content_steps SELECT command_id,'qa-security-recheck',team,task_id,state,result_json,receipt_json,updated_at FROM content_steps WHERE command_id=? AND step='qa-security'",(self.command['id'],))
            self.store.db.execute("UPDATE content_steps SET state='BLOCKED' WHERE command_id=? AND step IN ('qa-security','infrastructure')",(self.command['id'],))
        self.store.update_state(self.command['id'],'BLOCKED',{'reason':'fixture'})
        pipe.retry_confirmed(self.command['id'])
        archived=self.store.db.execute("SELECT step FROM content_steps WHERE step LIKE '%:attempt:%'").fetchall()
        self.assertEqual(len(archived),1)
        self.assertTrue(archived[0][0].startswith('infrastructure:attempt:'))

    def test_review_rejection_is_not_completion(self):
        class Reject(FakeWorker):
            def invoke(self,team,instruction,context):
                result,receipt=super().invoke(team,instruction,context)
                if team=='qa-security':
                    result={'verdict':'FIX_REQUIRED','summary':'fixture rejected','findings':['unsupported claim']}
                return result,receipt
        worker=Reject()
        pipe=self.pipeline(worker)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'BLOCKED')
        # Two corrections plus one bounded alternate topic; never fake PASS.
        self.assertEqual(worker.calls.count('content'),4)
        self.assertEqual(worker.calls.count('qa-security'),4)
        self.assertNotIn('publishing-analytics',worker.calls)

    def test_real_receipt_parser_requires_completion_and_valid_json(self):
        raw='\n'.join(json.dumps(e) for e in [
            {'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'verdict':'PASS','summary':'ok'})}},
            {'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}])
        result,usage=parse_events(raw)
        self.assertEqual(usage['input_tokens'],12)
        with self.assertRaises(RunnerBlocked):
            parse_events(raw.splitlines()[0])
        with self.assertRaises(RunnerBlocked):
            parse_events(raw+'\n'+json.dumps({'type':'turn.failed'}))

    def test_receipt_parser_accepts_short_json_preamble(self):
        raw='\n'.join(json.dumps(e) for e in [
            {'type':'item.completed','item':{'type':'agent_message','text':'결과입니다.\\n'+json.dumps({'verdict':'PASS','summary':'ok'})}},
            {'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}])
        result, _ = parse_events(raw)
        self.assertEqual(result['verdict'], 'PASS')

    def test_receipt_parser_accepts_completed_output_event(self):
        raw = '\n'.join(json.dumps(e) for e in [
            {'type': 'response.output_text.done', 'text': '{"verdict":"PASS","summary":"ok"}'},
            {'type': 'turn.completed', 'usage': {'input_tokens': 12, 'output_tokens': 3}},
        ])
        result, usage = parse_events(raw)
        self.assertEqual(result['verdict'], 'PASS')
        self.assertEqual(usage['output_tokens'], 3)

    def test_receipt_parser_accepts_content_blocks_from_cli_message(self):
        raw='\n'.join(json.dumps(e) for e in [
            {'type':'item.completed','item':{'type':'message','content':[{'type':'output_text','text':json.dumps({'verdict':'PASS','summary':'ok'})}]}},
            {'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}])
        result, _ = parse_events(raw)
        self.assertEqual(result['verdict'], 'PASS')

    def test_receipt_parser_accepts_nested_output_text_and_done_event(self):
        raw='\n'.join(json.dumps(e) for e in [
            {'type':'item.completed','item':{'type':'message','content':[{'type':'output_text','content':[{'output_text':json.dumps({'verdict':'PASS','summary':'ok'})}]}]}},
            {'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}])
        result, _ = parse_events(raw)
        self.assertEqual(result['verdict'], 'PASS')

    def test_economy_context_preserves_factual_qa_source_and_original(self):
        from src.content.worker import compact_context
        original={'source':{'text':'a'*12000,'url':URL},'draft':DRAFT,'completedChecks':[]}
        self.assertEqual(compact_context('qa-security',original)['source']['text'],original['source']['text'])
        self.assertEqual(len(compact_context('pm',original)['source']['text']),4200)
        self.assertNotIn('text',compact_context('design',original)['source'])
        self.assertEqual(len(original['source']['text']),12000)
        for team in ('pm','architecture','content','qa-security'):
            self.assertEqual(route_for_team(team),('gpt-5.6-terra','medium'))
        self.assertEqual(route_for_team('infrastructure'),('gpt-5.6-luna','low'))

    def test_invalid_model_config_never_falls_back(self):
        from unittest.mock import patch
        for config in [
            {'automaticFallback':True,'routes':{'content':['gpt-5.6-terra','medium']}},
            {'automaticFallback':False,'routes':{'content':['gpt-6-astra','high']}},
            {'automaticFallback':False,'routes':{'content':['unknown','medium']}},
        ]:
            with patch('pathlib.Path.read_text',return_value=json.dumps(config)):
                with self.assertRaises(RunnerBlocked):
                    route_for_team('content')


if __name__=='__main__':
    unittest.main()
