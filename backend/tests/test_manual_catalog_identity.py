from test_api import client, create_env
from app import main


def model(identity, *, status='active', label='模型'):
    return {'model': identity, 'label': {'zh_Hans': label}, 'status': status, 'model_properties': {'mode': 'chat', 'context_size': 8000}}


def provider(identity, models):
    return {'provider': identity, 'label': {'zh_Hans': '供应商'}, 'models': models}


def catalog(*groups):
    return {'data': list(groups)}


def dataset(identity, name='资料'):
    return {'id': identity, 'name': name, 'document_count': 1}


def dataset_page(rows, has_more=False):
    return {'data': rows, 'has_more': has_more}


def read_models(client, env, monkeypatch, payload):
    async def models(self, model_type):
        assert model_type == 'llm'
        return payload
    monkeypatch.setattr(main.DifyClient, 'models', models)
    return client.get(f"/api/environments/{env['id']}/models")


def read_rules(client, env, monkeypatch, payload, rules=None, calls=None):
    async def models(self, model_type):
        return payload
    async def parameters(self, path, model):
        if calls is not None:
            calls.append((path, model))
        return rules if rules is not None else {'data': [{'name': 'temperature', 'label': {'zh_Hans': '温度'}, 'type': 'float', 'min': 0, 'max': 1, 'default': 0.7}]}
    monkeypatch.setattr(main.DifyClient, 'models', models)
    monkeypatch.setattr(main.DifyClient, 'model_parameters', parameters)
    return client.get(f"/api/environments/{env['id']}/model-parameters", params={'provider': 'secret-provider/unit', 'model': 'secret-model-xyz'})


def test_models_reject_duplicate_and_conflicting_identities_with_static_409(client, monkeypatch):
    env = create_env(client)
    for payload in (
        catalog(provider('secret-provider/unit', [model('secret-model-xyz'), model('secret-model-xyz')])),
        catalog(provider('secret-provider/unit', [model('secret-model-xyz', status='active'), model('secret-model-xyz', status='disabled')])),
        catalog(provider('secret-provider/unit', [model('secret-model-xyz')]), provider('secret-provider/unit', [model('secret-model-xyz', label='另一个名称')])),
    ):
        response = read_models(client, env, monkeypatch, payload)
        assert response.status_code == 409
        assert 'secret-provider' not in response.text and 'secret-model-xyz' not in response.text and '另一个名称' not in response.text
        assert response.json() == {'detail': '模型目录包含重复或相互冲突的供应商标识与模型标识，已拒绝本次结果；请核对 Dify 实例模型配置后重新读取。'}


def test_models_allow_same_model_across_providers_and_distinct_models(client, monkeypatch):
    env = create_env(client)
    payload = catalog(
        provider('provider/one', [model('shared-model'), model('only-one')]),
        provider('provider/two', [model('shared-model')]),
    )
    response = read_models(client, env, monkeypatch, payload)
    assert response.status_code == 200
    rows = response.json()['data']
    assert [(r['provider'], r['model']) for r in rows] == [
        ('provider/one', 'shared-model'), ('provider/one', 'only-one'), ('provider/two', 'shared-model')]


def test_model_parameters_skip_rule_call_on_identity_conflict(client, monkeypatch):
    env = create_env(client)
    calls = []
    for payload in (
        catalog(provider('secret-provider/unit', [model('secret-model-xyz'), model('secret-model-xyz')])),
        catalog(provider('secret-provider/unit', [model('secret-model-xyz', status='active'), model('secret-model-xyz', status='disabled')])),
    ):
        calls.clear()
        response = read_rules(client, env, monkeypatch, payload, calls=calls)
        assert response.status_code == 409
        assert calls == []
        assert 'secret-provider' not in response.text and 'secret-model-xyz' not in response.text


def test_model_parameters_reject_duplicate_rule_names_without_echo(client, monkeypatch):
    env = create_env(client)
    default_catalog = catalog(provider('secret-provider/unit', [model('secret-model-xyz')]))
    for rules in (
        {'data': [{'name': 'secret-rule', 'type': 'float'}, {'name': 'secret-rule', 'type': 'float'}]},
        {'data': [{'name': 'secret-rule', 'type': 'float', 'default': 0.1}, {'name': 'secret-rule', 'type': 'int', 'default': 1}]},
    ):
        response = read_rules(client, env, monkeypatch, default_catalog, rules=rules)
        assert response.status_code == 409
        assert 'secret-rule' not in response.text and 'secret-provider' not in response.text
        assert response.json() == {'detail': '模型参数规则包含重复或相互冲突的参数名，已拒绝本次结果；请核对 Dify 实例模型参数配置后重新读取。'}
    rules = {'data': [{'name': 'temperature', 'type': 'float'}, {'name': 'max_tokens', 'type': 'int'}]}
    ok = read_rules(client, env, monkeypatch, default_catalog, rules=rules)
    assert ok.status_code == 200 and [r['name'] for r in ok.json()['data']] == ['temperature', 'max_tokens']


def test_model_parameters_keep_unavailable_and_format_protections(client, monkeypatch):
    env = create_env(client)
    calls = []
    response = read_rules(client, env, monkeypatch, catalog(provider('secret-provider/unit', [model('secret-model-xyz', status='disabled')])), calls=calls)
    assert response.status_code == 422 and calls == []
    calls.clear()
    response = read_rules(client, env, monkeypatch, catalog(provider('secret-provider/unit', [model('secret-model-xyz')])), rules={'data': None}, calls=calls)
    assert response.status_code == 502 and calls
    response = read_rules(client, env, monkeypatch, catalog(provider('secret-provider/unit', [model('secret-model-xyz')])),
                          rules={'data': [{'name': 'temperature'}, {'name': 'temperature'}]}, calls=calls)
    assert response.status_code == 409


def test_datasets_reject_duplicate_and_conflicting_ids_with_static_409(client, monkeypatch):
    env = create_env(client)
    for source in ('console', 'service'):
        attr = 'console_datasets' if source == 'console' else 'datasets'
        for payload in (
            dataset_page([dataset('secret-dataset', 'Alpha'), dataset('secret-dataset', 'Alpha')]),
            dataset_page([dataset('secret-dataset', 'Alpha'), dataset('secret-dataset', 'Renamed')]),
        ):
            async def handler(self, page, limit, payload=payload):
                return payload
            monkeypatch.setattr(main.DifyClient, attr, handler)
            response = client.get(f"/api/environments/{env['id']}/datasets?page=1&limit=100&source={source}")
            assert response.status_code == 409
            assert 'secret-dataset' not in response.text and 'Alpha' not in response.text and 'Renamed' not in response.text
            assert response.json() == {'detail': '知识库目录包含重复或相互冲突的知识库标识，已拒绝本次结果；请核对 Dify 实例知识库配置后重新读取。'}


def test_datasets_allow_same_name_different_ids_and_preserve_legacy_protections(client, monkeypatch):
    env = create_env(client)
    async def console(self, page, limit):
        return dataset_page([dataset('dataset-a', '同名知识库'), dataset('dataset-b', '同名知识库')], has_more=True)
    monkeypatch.setattr(main.DifyClient, 'console_datasets', console)
    response = client.get(f"/api/environments/{env['id']}/datasets?page=1&limit=100&source=console")
    assert response.status_code == 200 and [d['id'] for d in response.json()['data']] == ['dataset-a', 'dataset-b']
    async def denied(*args, **kwargs):
        raise main.DifyError('Dify 返回 HTTP 403。')
    monkeypatch.setattr(main.DifyClient, 'datasets', denied)
    denied_response = client.get(f"/api/environments/{env['id']}/datasets?source=service")
    assert denied_response.status_code == 502 and '无权读取全局目录' in denied_response.text and '不会自动扩大' in denied_response.text
    async def malformed(self, page, limit):
        return {'data': 'not-a-list', 'has_more': False}
    monkeypatch.setattr(main.DifyClient, 'console_datasets', malformed)
    assert client.get(f"/api/environments/{env['id']}/datasets?source=console").status_code == 502
    async def changed(self, page, limit):
        record = main.store.get('environment', env['id'])
        record['base_url'] = 'https://changed.example'
        main.store.put('environment', env['id'], record)
        return dataset_page([dataset('dataset-a')])
    monkeypatch.setattr(main.DifyClient, 'console_datasets', changed)
    assert client.get(f"/api/environments/{env['id']}/datasets?source=console").status_code == 409
