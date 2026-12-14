import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.control.server import ControlService, classify_intent
from src.content.worker import ContentWorker
from src.control.runner import CodexRunner, RunnerConfig, RunnerBlocked
from src.content.sources import select_source


class TeamBriefTests(unittest.TestCase):
    def test_sandbox_failure_prevents_model_call(self):
        runner=CodexRunner(RunnerConfig(True,'/bin/true',Path.cwd(),30,True,'codex_subscription'))
        with patch('src.control.runner.shutil.which',return_value='/usr/bin/bwrap'), patch('src.control.runner.subprocess.run') as run:
            run.return_value.returncode=1
            with self.assertRaisesRegex(RunnerBlocked,'모델은 호출하지'):
                runner.invoke({'id':'cmd_test','target_team':'development','intent':'development','text':'수정'}, {})
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0][0],'/usr/bin/bwrap')

    def test_status_gates_runner_before_model_call_when_sandbox_is_unavailable(self):
        runner=CodexRunner(RunnerConfig(True,'/bin/true',Path.cwd(),30,True,'codex_subscription'))
        with patch('src.control.runner.shutil.which',return_value='/usr/bin/bwrap'), patch('src.control.runner.subprocess.run') as run:
            run.return_value.returncode=1
            run.return_value.stderr='bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted'
            info=runner.status()
            self.assertFalse(info['ready'])
            self.assertEqual(info['status'],'BLOCKED')
            self.assertFalse(info['sandboxReady'])
            self.assertIn('NETLINK_ROUTE',info['reason'])
    def test_generic_request_uses_disclosed_default_not_chat_words(self):
        source=select_source('콘텐츠 만들어줘')
        self.assertEqual(source['query'],'생활 정리 수납 실천 팁')
        self.assertEqual(select_source('파이썬 로깅 글 작성')['source_type'],'search')
    def test_operational_questions_are_not_topics_or_code_changes(self):
        for text in ('왜멈춤', '왜 작업안하는데', '왜 멈췄어?', '지금까지 멈춰있는 작업 다 다시실행해, 자료가부족하면 자료를 더 조사해'):
            self.assertEqual(classify_intent(text), 'operations')
        self.assertEqual(classify_intent('프로세스가 멈추는 버그를 코드로 수정해줘'), 'development')
        self.assertNotEqual(classify_intent('왜 멈춤 기능이 필요한가'), 'operations')
        self.assertEqual(classify_intent('왜 멈춤이라는 주제로 글을 작성해줘'), 'content_run')

    def test_status_question_overrides_stale_content_selector_without_model(self):
        with tempfile.TemporaryDirectory() as td:
            service=ControlService(Path(td)/'control.sqlite3')
            service._stop.set();service._runner.join(2)
            old=service.store.create_command('owner',{'clientRequestId':'old','text':'주방 정리 콘텐츠 작성'})
            service.store.update_state(old['id'],'BLOCKED',{'reason':'research: 자료 부족'})
            command=service.store.create_command('owner',{'clientRequestId':'why','text':'왜멈춤','requestKind':'content_run'})
            with patch.object(service.runner,'invoke') as invoke, patch.object(service.content,'run') as content:
                service._process(command)
                invoke.assert_not_called();content.assert_not_called()
            result=service.store.get_command(command['id'])
            self.assertEqual(result['state'],'COMPLETED')
            self.assertIn('주방 정리',result['result']['summary'])
            self.assertIn('자료 부족',result['result']['summary'])
            self.assertEqual(service.store.get_command(old['id'])['state'],'BLOCKED')
            service.close()

    def test_brief_distinguishes_drafting_from_publication(self):
        worker=ContentWorker(CodexRunner(RunnerConfig(False,'/bin/true',Path.cwd(),30,False,'codex_subscription')))
        prompt=worker.build_prompt('research','자료에서 근거 추출',{'source':{'use_allowed':False,'source_type':'community','text':'서랍 정리 경험'}})
        self.assertIn('use_allowed=false is a publication restriction',prompt)
        self.assertIn('alternate_topic',prompt)
        self.assertIn('source is optional',prompt)
        self.assertIn('do not claim to have searched',prompt)
        self.assertIn('not a prerequisite',prompt)
