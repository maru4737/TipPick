import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from src.control.server import classify_intent, ControlService
from src.control.store import ControlStore, ConflictError, ValidationError
from src.control.runner import CodexRunner, RunnerConfig, InvocationResult


class DevelopmentFlowTests(unittest.TestCase):
    def test_interrupted_development_is_not_fake_running(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'control.sqlite3'
            store=ControlStore(path)
            command=store.create_command('owner',{'clientRequestId':'restart','text':'UI 수정'})
            task=store.add_task(command['id'],'UI 수정','development')
            store.update_task(task['taskId'],'RUNNING','gpt-5.6-terra',{})
            store.update_state(command['id'],'RUNNING')
            store.close()
            service=ControlService(path)
            self.assertEqual(service.store.get_command(command['id'])['state'],'BLOCKED')
            self.assertEqual(service.store.list_tasks()[0]['status'],'BLOCKED')
            service.close()

    def test_status_query_needs_no_model(self):
        with tempfile.TemporaryDirectory() as td:
            service=ControlService(Path(td)/'control.sqlite3')
            service._stop.set();service._runner.join(2)
            command=service.store.create_command('owner',{'clientRequestId':'query','text':'현재 상태 보여줘'})
            with patch.object(service.runner,'invoke') as invoke:
                service._process(command)
                invoke.assert_not_called()
            self.assertEqual(service.store.get_command(command['id'])['state'],'COMPLETED')
            service.close()

    def test_blog_ui_is_development_not_content(self):
        for text in ('블로그 UI를 고쳐줘', '블로그에 검색 기능 추가해', '블로그를 뜯어고쳐줘'):
            self.assertEqual(classify_intent(text), 'development')
        self.assertEqual(classify_intent('결혼 지원금 글을 작성해줘'), 'content_run')
        self.assertEqual(classify_intent('예산 정책 변경'), 'policy_change')

    def test_followup_dedupes_with_link_and_stage(self):
        with tempfile.TemporaryDirectory() as td:
            store = ControlStore(Path(td)/'control.sqlite3')
            parent = store.create_command('owner', {'clientRequestId':'parent','text':'블로그 수정'})
            data = {'clientRequestId':'follow','text':'이 오류를 고쳐줘','parentCommandId':parent['id'], 'stage':'development','requestKind':'development'}
            first = store.create_command('owner', data)
            self.assertEqual(store.create_command('owner', data)['id'], first['id'])
            with self.assertRaises(ConflictError):
                store.create_command('owner', {**data,'stage':'review'})
            with self.assertRaises(ValidationError):
                store.create_command('owner', {**data,'clientRequestId':'bad','parentCommandId':'missing'})
            store.close()

    def test_workspace_excludes_runtime_and_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'src').mkdir()
            (root/'src'/'safe.py').touch()
            (root/'src'/'secret.key').touch()
            (root/'src'/'link').symlink_to('/etc')
            (root/'work').mkdir()
            (root/'work'/'private.sqlite3').touch()
            runner=CodexRunner(RunnerConfig(True,'/bin/true',root,30,True,'codex_subscription'))
            stage=runner.prepare_workspace({'id':'cmd_test','intent':'development'})
            self.assertTrue((stage/'src'/'safe.py').exists())
            self.assertFalse((stage/'src'/'secret.key').exists())
            self.assertFalse((stage/'src'/'link').exists())
            self.assertFalse((stage/'work').exists())

    def test_development_dispatch_and_context_without_global_hold(self):
        with tempfile.TemporaryDirectory() as td:
            service=ControlService(Path(td)/'control.sqlite3')
            service._stop.set();service._runner.join(2)
            parent=service.store.create_command('owner',{'clientRequestId':'old','text':'블로그 카드 디자인 수정'})
            service.store.update_state(parent['id'],'BLOCKED',{'reason':'이전 작업 오류'})
            command=service.store.create_command('owner',{'clientRequestId':'new','text':'고쳐줘','requestKind':'development','parentCommandId':parent['id'],'stage':'development'})
            result=InvocationResult('SUCCEEDED','gpt-5.6-terra','medium',0,1,'수정과 테스트 완료','UNKNOWN')
            with patch.object(service.runner,'status',return_value={'ready':True}), patch.object(service.runner,'invoke',return_value=result) as invoke:
                service._process(command)
                routed=invoke.call_args.args[0]
                self.assertEqual(routed['target_team'],'development')
                self.assertEqual(routed['context']['stage'],'development')
            self.assertEqual(service.store.get_command(command['id'])['state'],'REVIEW_REQUIRED')
            self.assertEqual(service.store.get_command(parent['id'])['state'],'BLOCKED')
            service.close()

    def test_prompt_contains_scoped_owner_request(self):
        runner=CodexRunner(RunnerConfig(False,'/bin/true',Path.cwd(),30,True,'codex_subscription'))
        text=runner.prompt_for({'intent':'development','text':'버튼 수정','context':{'stage':'review'}},{},'gpt-5.6-terra','medium')
        self.assertIn('edit the relevant source',text)
        self.assertIn('review',text)
        self.assertIn('Do not claim production deployment',text)
