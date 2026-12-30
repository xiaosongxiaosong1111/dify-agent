import asyncio
import copy
import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from test_api import client
from test_run_diagnostics import APP, diagnose, recorded
from app import main
from app.run_diagnostics import binding

MESSAGE = 'edcc4b1c-2ab2-4e21-aef1-898ae8d983dc'
CONVERSATION = 'cb350c57-ee0e-4642-9b10-ab3e46a98e3b'
REMOTE = '5b66dc55-cce6-4457-bd4b-8f48ecdfc1bd'
OTHER = '895a778d-e2b2-4c41-9e26-5b08747dd59b'
MESSAGE_PATH = f'/console/api/apps/{APP}/messages/{MESSAGE}'
MESSAGE_BODY = json.dumps({
    'id': MESSAGE,
    'conversation_id': CONVERSATION,
    'workflow_run_id': REMOTE,
    'query': '回环合成问题-不得入库',
    'answer': '回环合成正文-不得入库',
    'message': {'password': '回环合成私有字段'},
}, ensure_ascii=False).encode('utf-8')


class BlockedRequest(RuntimeError):
    pass


class _ObservedStream(httpx.AsyncByteStream):
    """Pass through the original response stream while recording only delivery metadata."""

    def __init__(self, inner, observer):
        self.inner = inner
        self.observer = observer
        self.closed = False

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        async for chunk in self.inner:
            self.observer._digest.update(chunk)
            self.observer.body_bytes += len(chunk)
            yield chunk
        self.observer.body_sha256 = self.observer._digest.hexdigest()
        self.observer.record('response_body_delivered')

    async def aclose(self):
        if self.closed:
            return
        self.closed = True
        try:
            await self.inner.aclose()
        finally:
            self.observer.stream_closed = True


class LoopbackObserver:
    """Allow exactly one loopback GET once, pausing after response headers arrive."""

    def __init__(self, original, exact_url, pause_callback):
        if not callable(pause_callback):
            raise TypeError('pause callback must be callable')
        self.original = original
        self.exact_url = exact_url
        self.pause_callback = pause_callback
        self.events = []
        self.violations = []
        self.allowed_count = 0
        self.unconsumed_before_pause = False
        self.body_bytes = 0
        self.body_sha256 = None
        self.stream_closed = False
        self._digest = hashlib.sha256()

    @staticmethod
    def _stamp():
        return time.monotonic(), datetime.now(timezone.utc).isoformat()

    def record(self, stage):
        monotonic, utc = self._stamp()
        self.events.append({'stage': stage, 'monotonic': monotonic, 'utc': utc})

    def reject(self, reason):
        monotonic, utc = self._stamp()
        self.violations.append({'stage': 'transport_rejected', 'reason': reason,
                                'monotonic': monotonic, 'utc': utc})
        raise BlockedRequest(reason)

    async def handle_async_request(self, transport, request):
        if request.method != 'GET':
            self.reject('method_not_allowed')
        if str(request.url) != self.exact_url:
            self.reject('url_not_allowed')
        if self.allowed_count:
            self.reject('duplicate_dispatch')
        self.allowed_count += 1
        self.record('request_sent')
        response = await self.original(transport, request)
        self.record('response_headers_received')
        if response.status_code != 200:
            await response.aclose()
            self.reject('unexpected_status')
        if response.is_redirect or response.history:
            await response.aclose()
            self.reject('redirect_not_allowed')
        if response.is_stream_consumed or response.is_closed:
            await response.aclose()
            self.reject('stream_already_consumed')
        self.unconsumed_before_pause = True
        try:
            self.pause_callback()
        except BaseException:
            await response.aclose()
            raise
        self.record('pause_acknowledged')
        response.stream = _ObservedStream(response.stream, self)
        return response


class _MessageServer:
    def __init__(self, expected_path, body):
        self.expected_path = expected_path
        self.body = body
        self.release_body = threading.Event()
        self.body_written = threading.Event()
        self.request_count = 0
        self.matched_count = 0
        self.forbidden_count = 0
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def _count(self, matched):
                with owner._lock:
                    owner.request_count += 1
                    if matched:
                        owner.matched_count += 1
                    else:
                        owner.forbidden_count += 1

            def do_GET(self):
                matched = self.path == owner.expected_path
                self._count(matched)
                if not matched:
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(owner.body)))
                self.send_header('Connection', 'close')
                self.end_headers()
                self.wfile.flush()
                if not owner.release_body.wait(timeout=10):
                    return
                try:
                    self.wfile.write(owner.body)
                    self.wfile.flush()
                except OSError:
                    return
                owner.body_written.set()

            def do_POST(self):
                self._count(False)
                self.send_response(405)
                self.send_header('Content-Length', '0')
                self.end_headers()

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        self.base_url = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def release(self):
        self.release_body.set()

    def close(self):
        self.release_body.set()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def _install_observer(monkeypatch, observer, sync_violations=None):
    async def observed(transport, request):
        return await observer.handle_async_request(transport, request)

    def forbidden_sync(transport, request):
        if sync_violations is not None:
            sync_violations.append('sync_transport_forbidden')
        observer.reject('sync_transport_forbidden')

    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', observed)
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden_sync)


def test_message_response_headers_then_pause_stops_run_and_node_reads(client, monkeypatch):
    task, run = recorded(client)
    server = _MessageServer(MESSAGE_PATH, MESSAGE_BODY).start()
    sync_violations = []
    try:
        env = main.store.get('environment', task['environment_id'])
        env['base_url'] = server.base_url
        main.store.put('environment', env['id'], env)
        main.store.set_secret(env['id'], 'console_token', 'local-fake-token')
        run.update(app_type='advanced-chat', app_id=APP, status='success', error='',
                   environment_binding=binding(env), result={
                       'event': 'message', 'mode': 'advanced-chat', 'task_id': OTHER,
                       'id': MESSAGE, 'message_id': MESSAGE, 'conversation_id': CONVERSATION,
                       'answer': '本地已保存答复', 'metadata': {}})
        main.save_task(task)
        before = copy.deepcopy(run)
        task_before = main.get_task(task['id'])
        budget_before = copy.deepcopy(main.store.get('task_budget', task['id']))

        original = httpx.AsyncHTTPTransport.handle_async_request

        def pause_then_release():
            paused = main.pause(task['id'])
            assert paused['status'] == 'paused'
            server.release()

        observer = LoopbackObserver(original, server.base_url + MESSAGE_PATH, pause_then_release)
        _install_observer(monkeypatch, observer, sync_violations)
        response = diagnose(client, task, True)
        if response.status_code == 200:
            observer.record('diagnostic_persisted')
        assert response.status_code == 200, response.text
        report = response.json()

        assert report['trace_state'] == 'paused'
        assert report['pause_reason'] == 'task_paused_during_diagnosis'
        assert report['pause_stage'] == 'message_resolve:request.after_response'
        assert report['remote_run_id'] is None
        assert report['nodes'] == [] and report['node_count'] == 0
        assert report.get('remote_status') is None and 'remote_id_resolution' not in report
        assert report['verification'] == 'diagnostic_evidence_only'

        saved = main.get_task(task['id'])
        assert saved['status'] == 'paused'
        assert saved['pause_generation'] == task_before.get('pause_generation', 0) + 1
        assert saved['revision'] == task['revision'] and saved['configuration_confirmed']
        saved_run = saved['runs'][-1]
        assert {k: v for k, v in saved_run.items() if k != 'diagnostics'} == before
        assert len(saved_run['diagnostics']) == 1
        diagnostic = saved_run['diagnostics'][0]
        assert diagnostic['id'] == report['id']
        assert diagnostic['trace_state'] == 'paused'
        assert diagnostic['pause_reason'] == 'task_paused_during_diagnosis'
        assert diagnostic['nodes'] == [] and diagnostic['node_count'] == 0
        assert 'remote_id_resolution' not in diagnostic
        assert diagnostic['verification'] == 'diagnostic_evidence_only'
        assert main.store.get('task_budget', task['id']) == budget_before

        assert server.matched_count == 1 and server.request_count == 1
        assert server.forbidden_count == 0 and server.body_written.is_set()
        assert observer.allowed_count == 1 and observer.violations == []
        assert sync_violations == []
        assert observer.unconsumed_before_pause is True and observer.stream_closed is True
        assert observer.body_bytes == len(MESSAGE_BODY)
        assert observer.body_sha256 == hashlib.sha256(MESSAGE_BODY).hexdigest()
        assert [e['stage'] for e in observer.events] == [
            'request_sent', 'response_headers_received', 'pause_acknowledged',
            'response_body_delivered', 'diagnostic_persisted']
        for event in observer.events:
            assert set(event) == {'stage', 'monotonic', 'utc'}
            assert isinstance(event['monotonic'], float)
            assert event['utc'].endswith('+00:00')
            datetime.fromisoformat(event['utc'])
        assert all(a['monotonic'] <= b['monotonic'] for a, b in zip(observer.events, observer.events[1:]))
        stored_text = json.dumps(saved, ensure_ascii=False)
        report_text = json.dumps(report, ensure_ascii=False)
        for marker in ('回环合成问题-不得入库', '回环合成正文-不得入库', '回环合成私有字段'):
            assert marker not in stored_text and marker not in report_text
    finally:
        server.close()


def test_loopback_observer_blocks_other_methods_urls_and_duplicate_dispatch(monkeypatch):
    server = _MessageServer(MESSAGE_PATH, MESSAGE_BODY).start()
    try:
        original = httpx.AsyncHTTPTransport.handle_async_request
        exact_url = server.base_url + MESSAGE_PATH
        observer = LoopbackObserver(original, exact_url, server.release)
        _install_observer(monkeypatch, observer)

        async def exercise():
            transport = httpx.AsyncHTTPTransport(proxy=None)
            async with httpx.AsyncClient(transport=transport, follow_redirects=False, timeout=10) as http:
                response = await http.get(exact_url)
                assert response.status_code == 200 and response.content == MESSAGE_BODY
                with pytest.raises(BlockedRequest):
                    await http.post(exact_url)
                with pytest.raises(BlockedRequest):
                    await http.get(server.base_url + f'/console/api/apps/{APP}/workflow-runs/{REMOTE}')
                with pytest.raises(BlockedRequest):
                    await http.get(exact_url)

        asyncio.run(exercise())
        with pytest.raises(BlockedRequest):
            with httpx.Client(transport=httpx.HTTPTransport(proxy=None), follow_redirects=False, timeout=10) as http:
                http.get(exact_url)

        assert observer.allowed_count == 1
        assert [v['reason'] for v in observer.violations] == [
            'method_not_allowed', 'url_not_allowed', 'duplicate_dispatch', 'sync_transport_forbidden']
        assert all(v['stage'] == 'transport_rejected' and v['utc'].endswith('+00:00')
                   for v in observer.violations)
        assert server.matched_count == 1 and server.request_count == 1 and server.forbidden_count == 0
        assert observer.stream_closed is True
        assert observer.body_bytes == len(MESSAGE_BODY)
        assert observer.body_sha256 == hashlib.sha256(MESSAGE_BODY).hexdigest()
        assert [e['stage'] for e in observer.events] == [
            'request_sent', 'response_headers_received', 'pause_acknowledged',
            'response_body_delivered']
    finally:
        server.close()
