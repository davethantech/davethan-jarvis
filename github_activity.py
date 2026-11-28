"""Read-only activity adapter for one explicitly configured test repository."""
import re
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import Depends, HTTPException

from integrations import config, enabled
from credentials import secret

PAGE_LIMIT = 3
PAGE_SIZE = 100


def activity():
    enabled('JARVIS_GITHUB_ACTIVITY_ENABLED')
    repo, = config('JARVIS_GITHUB_ACTIVITY_REPO')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}', repo) or repo.endswith(('/.', '/..')):
        raise HTTPException(503, 'GitHub repository configuration is invalid')
    since = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2026-03-10'}
    token = secret('JARVIS_GITHUB_ACTIVITY_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with httpx.Client(base_url='https://api.github.com', headers=headers,
                      timeout=5, follow_redirects=False, trust_env=False) as client:
        commits = 0
        more_commits = False
        for page in range(1, PAGE_LIMIT + 1):
            response = client.get(f'/repos/{repo}/commits', params={
                'since': since, 'per_page': PAGE_SIZE, 'page': page,
            })
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
                raise ValueError('Invalid commit list')
            commits += len(rows)
            more_commits = 'next' in response.links
            if not more_commits:
                break
        response = client.get('/search/issues', params={
            'q': f'repo:{repo} is:pr created:>={since}', 'per_page': 1,
        })
        response.raise_for_status()
        search = response.json()
        count = search['total_count']
        if type(count) is not int or count < 0 or type(search['incomplete_results']) is not bool:
            raise ValueError('Invalid pull request count')
    return {
        'repository': repo, 'since': since, 'commits': commits, 'pull_requests': count,
        'commits_truncated': more_commits, 'pull_requests_incomplete': search['incomplete_results'],
    }


def install(m):
    @m.app.get('/api/github/activity')
    def repository_activity(u=Depends(m.perm('manage'))):
        try:
            return activity()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(502, 'GitHub activity read failed')
