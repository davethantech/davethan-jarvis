"""Generate disposable workflow fixtures through the provider contract."""
import json

from event_sources import Source, normalize


SAMPLES = {
    'WF02': [('state', 'degraded')], 'WF08': [('topic', 'billing')],
    'WF09': [('days_remaining', 1), ('completed', False)], 'WF10': [],
    'WF11': [('impact', 'service_down'), ('topic', 'technical')],
    'WF12': [('days_remaining', 5), ('completed', False)], 'WF13': [('outcome', 'missing')],
    'WF14': [('days_remaining', 20), ('completed', False)], 'WF16': [('severity', 'critical')],
    'WF17': [], 'WF18': [], 'WF19': [('error_count', 10), ('window_minutes', 2)], 'WF20': [],
}


def fixture(workflow):
    source = Source(
        workflow=workflow, name='fixture', url='https://provider.test.invalid/list', host='provider.test.invalid',
        token_credential='JARVIS_SOURCE_FIXTURE_TOKEN', items='data.items', identity='source_id',
        fields={field: 'values.' + field for field, _ in SAMPLES[workflow]},
    )
    payload = {'data': {'items': [{
        'source_id': workflow, 'revision': 1, 'asset': 'Disposable service',
        'values': dict(SAMPLES[workflow]), 'private': 'omitted',
    }]}}
    return source, payload


if __name__ == '__main__':
    print(json.dumps({workflow: events[0] for workflow, events in (
        normalize(*fixture(id)) for id in SAMPLES
    )}))
