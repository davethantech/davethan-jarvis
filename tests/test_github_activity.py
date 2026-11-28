import httpx
from test_app import clients
import github_activity


def test_github_adapter_uses_fixed_destination_and_redacts(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_GITHUB_ACTIVITY_ENABLED', '1')
    monkeypatch.setenv('JARVIS_GITHUB_ACTIVITY_REPO', 'fixtures/repository')
    monkeypatch.setenv('JARVIS_GITHUB_ACTIVITY_TOKEN', 'fixture')
    requests = []
    client = httpx.Client

    def provider(request):
        requests.append(request)
        assert request.url.host == 'api.github.com'
        assert request.headers['Authorization'] == 'Bearer fixture'
        if request.url.path.endswith('/commits') and request.url.params['page'] == '1':
            return httpx.Response(200, json=[{'private': 'Fixture contents'}],
                                  headers={'Link': '<https://example.invalid/>; rel="next"'})
        if request.url.path.endswith('/commits'):
            return httpx.Response(200, json=[])
        assert request.url.params['q'].startswith('repo:fixtures/repository is:pr created:>=')
        return httpx.Response(200, json={'total_count': 7, 'incomplete_results': False})

    monkeypatch.setattr(github_activity.httpx, 'Client',
                        lambda **kwargs: client(transport=httpx.MockTransport(provider), **kwargs))
    assert employee.get('/api/github/activity').status_code == 403
    response = admin.get('/api/github/activity')
    assert response.status_code == 200
    assert response.json()['commits'] == 1
    assert response.json()['pull_requests'] == 7
    assert 'Fixture contents' not in response.text
    assert len(requests) == 3
