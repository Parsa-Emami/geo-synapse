# SPDX-License-Identifier: MIT
import json
import unittest
from scripts.mumbai_jobs import SOURCE, matrix


class JobSelectionTests(unittest.TestCase):
    def test_dispatch_and_recovery(self):
        request = json.loads(SOURCE.read_bytes())
        self.assertEqual(matrix('push', request)['include'], request['include'])
        self.assertEqual(len(matrix('workflow_dispatch', {})['include']), 16)
        job = dict(shard=0, size='8b')
        for batch in ([], [job, job], [dict(job, size='new')], [dict(job, shard=True)],
                      [dict(job, shard=8)], [dict(job, url='other')]):
            with self.assertRaises(ValueError):
                matrix('push', dict(request, include=batch))
        with self.assertRaises(ValueError):
            matrix('pull_request', request)
