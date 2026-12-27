# SPDX-License-Identifier: MIT
"""Select only fixed image batches, keeping image downloads independent of labels."""
import json
import os
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'docs/open-data/mumbai-retry.json'


def matrix(event, request):
    batches = [dict(size=s, shard=i) for s in ('8b', '2b') for i in range(8)]
    if event == 'workflow_dispatch':
        return dict(include=batches)
    if event != 'push' or set(request) != {'retry_of', 'include'} or type(request['retry_of']) is not int:
        raise ValueError('Unexpected event or plan')
    jobs = request['include']
    if (not isinstance(jobs, list) or not jobs
            or any(j not in batches or type(j['shard']) is not int for j in jobs)
            or len(jobs) != len({(j['size'], j['shard']) for j in jobs})):
        raise ValueError('Invalid retry batches')
    return dict(include=jobs)


if __name__ == '__main__':
    print('matrix=' + json.dumps(matrix(os.environ['GITHUB_EVENT_NAME'], json.loads(SOURCE.read_bytes()))))
