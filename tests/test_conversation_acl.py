import app as m
import llm_provider
from test_app import clients


def test_revoked_document_answer_is_not_reused_as_ai_context(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_AI_ENABLED', '1')
    monkeypatch.delenv('JARVIS_LLM_PROVIDER', raising=False)

    captured_histories = []

    def fake_generate(prompt, history, sources):
        captured_histories.append(list(history))
        return 'Answer generated for this turn.'

    monkeypatch.setattr(llm_provider, 'generate', fake_generate)

    doc = admin.post(
        '/api/documents',
        json={
            'title': 'Confidential project guide',
            'body': 'Orchid project internal details.',
            'visibility': 'staff',
        },
    ).json()['id']
    cid = employee.post(
        '/api/conversations', json={'title': 'Access revocation test'},
    ).json()['id']

    first = employee.post(
        f'/api/conversations/{cid}/turns',
        json={'prompt': 'Tell me about the orchid project.'},
    )
    assert first.status_code == 200
    assert first.json()['sources'] == [doc]

    # Simulate the administrator revoking the employee's document access.
    with m.db() as connection:
        connection.execute(
            "UPDATE documents SET visibility='admin' WHERE id=?", (doc,),
        )

    second = employee.post(
        f'/api/conversations/{cid}/turns',
        json={'prompt': 'What else should I know?'},
    )
    assert second.status_code == 200

    # The previous answer was grounded in a now-inaccessible source and must not
    # be sent back to the model as conversation history.
    assert captured_histories == [[], []]
    visible_history = employee.get(f'/api/conversations/{cid}').json()
    assert visible_history[0]['answer'] == (
        'Historical answer withheld because source access changed.'
    )
