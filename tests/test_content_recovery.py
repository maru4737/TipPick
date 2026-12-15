import json
import unittest
from types import SimpleNamespace
from tests import test_content_execution as fixtures
from tests.test_content_execution import FakeWorker, DRAFT, SOURCE
from src.blog.store import BlogStore, PublishGateError


class RecoveryTests(unittest.TestCase):
    setUp = fixtures.ContentExecutionTests.setUp
    tearDown = fixtures.ContentExecutionTests.tearDown
    pipeline = fixtures.ContentExecutionTests.pipeline

    def test_daily_limit_waiter_resumes_even_after_forty_calls(self):
        from src.control.server import ControlService
        from unittest.mock import patch
        self.store.update_state(self.command['id'], 'WAITING_FOR_QUOTA',
                                {'reason': 'daily content invocation cap reached (40)'})
        with patch.object(self.store, 'daily_model_invocation_count', return_value=100):
            ControlService._resume_quota_waiters(SimpleNamespace(store=self.store))
        self.assertEqual(self.store.get_command(self.command['id'])['state'], 'RECEIVED')

    def test_runner_does_not_starve_older_received_commands(self):
        from unittest.mock import Mock
        from src.control.server import ControlService
        for i in range(22):
            newer = self.store.create_command('owner', {'clientRequestId': f'newer-{i}', 'text': '상태 확인'})
            self.store.update_state(newer['id'], 'SUCCEEDED')
        processed = []
        service = SimpleNamespace(
            store=self.store, _stop=SimpleNamespace(wait=Mock(side_effect=[False, True])),
            _resume_quota_waiters=lambda: None, _resume_runner_waiters=lambda: None,
            _process=lambda command: processed.append(command['id']),
        )
        ControlService._runner_loop(service)
        self.assertEqual(processed, [self.command['id']])

    def test_optional_media_flag_allows_editorial_repair(self):
        pipe = self.pipeline(FakeWorker())
        for finding in ('media_required=false', 'media_required: false', 'image_required = false'):
            self.assertFalse(pipe._hard_review_blocker({
                'verdict': 'FIX_REQUIRED', 'summary': '도입 문단을 짧게 수정하세요.',
                'findings': [finding],
            }), finding)
        for finding in ('media_required=true', 'media_required=false; 저작권 미확인', 'budget exceeded'):
            self.assertTrue(pipe._hard_review_blocker({'findings': [finding]}), finding)

    def test_optional_image_editorial_review_reaches_publication(self):
        class EditorialWorker(FakeWorker):
            reviewed = False

            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'design' and not self.reviewed:
                    self.reviewed = True
                    result = {'verdict': 'FIX_REQUIRED', 'summary': '도입 문단을 짧게 수정하세요.',
                              'findings': ['media_required=false']}
                return result, receipt
        self.store.set_auto_publish(True, 'owner')
        self.pipeline(EditorialWorker()).run(self.command)
        result = self.store.get_command(self.command['id'])['result']
        self.assertEqual(result.get('publication'), 'PUBLISHED', result)

    def test_repeated_editorial_failure_uses_low_risk_alternative(self):
        class Alternative(FakeWorker):
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team,instruction,context)
                if team=='qa-security' and not context['source'].get('topic_switch_round'):
                    result={'verdict':'FIX_REQUIRED','summary':'구성 예시를 다시 작성하세요'}
                return result,receipt
        self.pipeline(Alternative()).run(self.command)
        cmd = self.store.get_command(self.command['id'])
        self.assertEqual(cmd['state'],'SUCCEEDED',cmd['result'])
        self.assertTrue(any(e['type']=='TOPIC_SWITCHED' for e in self.store.get_events(cmd['id'])))

    def test_original_tip_requires_review_and_unchanged_revision(self):
        blog = BlogStore(self.path/'blog.sqlite3')
        draft = {**DRAFT,'claims':[]}
        try:
            unreviewed = blog.save_reviewed_draft('unreviewed',draft,{},self.command['id'])
            with self.assertRaises(PublishGateError):
                blog.publish(unreviewed['id'])
            reviewed = blog.save_reviewed_draft('reviewed',draft,{},self.command['id'],independent_review={'verdict':'PASS'})
            blog.db.execute('UPDATE revisions SET body_markdown=body_markdown||? WHERE id=?',('추가된 문장',reviewed['current_revision_id']))
            blog.db.commit()
            with self.assertRaises(PublishGateError):
                blog.publish(reviewed['id'])
        finally:
            blog.close()

    def test_time_investment_is_not_financial_advice(self):
        from src.content.orchestrator import is_high_risk_draft
        self.assertFalse(is_high_risk_draft({'body_markdown':'끝낼 때는 3분만 투자하기. 하루에 10분을 투자해 정리해 보세요.'}))
        self.assertTrue(is_high_risk_draft({'body_markdown':'주식 투자로 수익을 얻으세요.'}))

    def test_incidental_caution_does_not_turn_a_life_tip_high_risk(self):
        from src.content.orchestrator import is_high_risk_draft
        self.assertFalse(is_high_risk_draft({'title':'오늘 바로 시작하는 집 정리 루틴', 'summary':'약품과 개인정보가 든 물건은 확인 후 처리합니다.', 'body_markdown':'생활 정리 팁'}))

    def test_requested_image_is_generated_qaed_inserted_and_published(self):
        class ImageWorker(FakeWorker):
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'design':
                    result = {'verdict':'FIX_REQUIRED', 'summary':'image required by owner request',
                              'findings':['media_required: true', 'media_reason="owner requested a cover image"']}
                if team == 'image-qa':
                    result = {'verdict':'FIX_REQUIRED', 'summary':'image hash must be checked',
                              'findings':['asset SHA-256 must be verified before approval']}
                return result, receipt
        self.command['text'] = '행사 찾는 방법을 이미지까지 포함해서 콘텐츠로 만들어 공개해줘'
        self.store.set_auto_publish(True, 'owner')
        self.pipeline(ImageWorker()).run(self.command)
        result = self.store.get_command(self.command['id'])['result']
        self.assertEqual(result.get('publication'), 'PUBLISHED', result)
        self.assertEqual(result.get('imageReview'), 'IMAGE_APPROVED', result)
        blog = BlogStore(self.path/'blog.sqlite3')
        try:
            article = blog.published()[0]
            self.assertGreaterEqual(article['rendered_safe_html'].count('/blog/assets/'), 2)
        finally:
            blog.close()

    def test_runner_waiting_jobs_resume_only_when_ready(self):
        from src.control.server import ControlService
        self.store.update_state(self.command['id'],'WAITING_FOR_RUNNER')
        fake = SimpleNamespace(store=self.store,runner=SimpleNamespace(status=lambda:{'ready':False}))
        ControlService._resume_runner_waiters(fake)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'WAITING_FOR_RUNNER')
        fake.runner.status = lambda:{'ready':True}
        ControlService._resume_runner_waiters(fake)
        self.assertEqual(self.store.get_command(self.command['id'])['state'],'RECEIVED')

    def test_quota_override_survives_queue_state_transition(self):
        self.store.update_state(self.command['id'], 'RECEIVED', {'manualQuotaOverride': True, 'approvedBy': 'owner'})
        self.store.update_state(self.command['id'], 'QUEUED')
        result = self.store.get_command(self.command['id'])['result']
        self.assertTrue(result['manualQuotaOverride'])

    def test_saved_draft_resumes_publication_without_model_calls(self):
        worker = FakeWorker()
        pipe = self.pipeline(worker)
        pipe.run(self.command)
        self.store.set_auto_publish(True, 'owner')
        count = len(worker.calls)
        pipe.run(self.command)
        result = self.store.get_command(self.command['id'])['result']
        self.assertEqual(result['publication'], 'PUBLISHED', result)
        self.assertEqual(len(worker.calls), count)
        pipe.run(self.command)
        self.assertEqual(self.store.get_command(self.command['id'])['result']['publication'], 'PUBLISHED')

    def test_final_qa_repair_is_revalidated(self):
        class FinalRepair(FakeWorker):
            def __init__(self):
                super().__init__()
                self.revisions = 0
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'content':
                    self.revisions += 1
                    result = {**DRAFT, 'title': '정리 팁 '+str(self.revisions)}
                if (team == 'publishing-analytics' and self.revisions == 1) or (team == 'qa-security' and self.revisions == 2):
                    result = {'verdict':'FIX_REQUIRED', 'summary':'문단 예시를 수정하세요'}
                return result, receipt
        worker = FinalRepair()
        self.pipeline(worker).run(self.command)
        cmd = self.store.get_command(self.command['id'])
        self.assertEqual(cmd['state'], 'SUCCEEDED', cmd['result'])
        self.assertEqual(worker.revisions, 3)
    def test_original_tip_reaches_publication_without_unused_source(self):
        class Original(FakeWorker):
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'content':
                    result = {**DRAFT, 'claims': [], 'title': '세탁 뒤 정리 습관'}
                if team == 'qa-security':
                    result = {'verdict': 'PASS', 'summary': '저위험 창작 생활 글', 'claim_reviews': []}
                return result, receipt
        self.store.set_auto_publish(True, 'owner')
        pipe = self.pipeline(Original())
        pipe.run(self.command)
        result = self.store.get_command(self.command['id'])['result']
        self.assertEqual(result.get('publication'), 'PUBLISHED', result)
        blog = BlogStore(self.path/'blog.sqlite3')
        try:
            self.assertNotIn('출처:', blog.published()[0]['body_markdown'])
        finally:
            blog.close()

    def test_second_review_request_repairs_and_revalidates_final_text(self):
        class Twice(FakeWorker):
            def __init__(self):
                super().__init__()
                self.revisions = 0
            def invoke(self, team, instruction, context):
                result, receipt = super().invoke(team, instruction, context)
                if team == 'content':
                    self.revisions += 1
                    result = {**DRAFT, 'title': '정리 팁 '+str(self.revisions)}
                if team == 'publishing-analytics' and self.revisions < 3:
                    result = {'verdict': 'FIX_REQUIRED', 'summary': '문단의 구체적인 순서를 보완하세요', 'findings': ['예시를 보완하세요']}
                return result, receipt
        pipe = self.pipeline(Twice())
        pipe.run(self.command)
        cmd = self.store.get_command(self.command['id'])
        self.assertEqual(cmd['state'], 'SUCCEEDED', cmd['result'])
        blog = BlogStore(self.path/'blog.sqlite3')
        try:
            self.assertEqual(blog.article(cmd['result']['articleId'])['title'], '정리 팁 3')
        finally:
            blog.close()
        rows = self.store.db.execute("SELECT result_json FROM content_steps WHERE command_id=? AND team='qa-security'", (self.command['id'],)).fetchall()
        self.assertGreater(len(rows), 1, '최종 수정본의 독립 QA가 누락됨')
