"""Send the test outcome and any completed deployment to OpenObserve."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def build_events(env):
    run_id = env['GITHUB_RUN_ID']
    attempt = env['GITHUB_RUN_ATTEMPT']
    repository = env['GITHUB_REPOSITORY']
    test_result = env['CI_TEST_RESULT']
    deploy_result = env['CI_DEPLOY_RESULT']
    common = {
        'repository': repository,
        'commit_sha': env['GITHUB_SHA'],
        'branch': env['GITHUB_REF_NAME'],
        'actor': env['GITHUB_TRIGGERING_ACTOR'],
        'event_trigger': env['GITHUB_EVENT_NAME'],
        'run_id': run_id,
        'run_attempt': attempt,
        'run_url': f'{env["GITHUB_SERVER_URL"]}/{repository}/actions/runs/{run_id}',
        'test_result': test_result,
        'deploy_result': deploy_result,
    }

    def event(kind, status, **extra):
        return {
            **common, **extra,
            'event_type': kind, 'status': status,
            'event_id': f'{repository}:{run_id}:{attempt}:{kind}',
        }

    events = [event('test_run', test_result)]
    if deploy_result == 'success':
        events.append(event('deployment_completed', 'success', destination='ec2'))
    return events


def main():
    url = os.environ.get('OPENOBSERVE_INGEST_URL', '')
    auth = os.environ.get('OPENOBSERVE_AUTHORIZATION', '').strip()
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or not parsed.path.endswith('/_json'):
        raise SystemExit('Configura una URL HTTPS de ingesta terminada en /_json.')
    if not auth or '\n' in auth or '\r' in auth:
        raise SystemExit('Configura el valor del encabezado Authorization en GitHub.')
    events = build_events(os.environ)
    request = Request(
        url,
        data=json.dumps(events).encode('utf-8'),
        headers={'Authorization': auth, 'Content-Type': 'application/json'},
    )
    try:
        with build_opener(NoRedirect).open(request, timeout=20) as response:
            summary = json.load(response)
    except HTTPError as error:
        raise SystemExit(f'OpenObserve devolvió HTTP {error.code}. Revisa el endpoint y sus permisos.') from None
    except (URLError, TimeoutError, ValueError):
        raise SystemExit('No se pudo obtener una respuesta JSON de OpenObserve.') from None
    statuses = summary.get('status', []) if isinstance(summary, dict) else []
    if not statuses or any(item.get('failed', 0) for item in statuses):
        raise SystemExit('OpenObserve no confirmó la ingesta de todos los eventos.')
    if sum(item.get('successful', 0) for item in statuses) != len(events):
        raise SystemExit('La cantidad de eventos aceptados no coincide con la cantidad enviada.')
    print(f'OpenObserve aceptó {len(events)} evento(s).')


if __name__ == '__main__':
    main()
