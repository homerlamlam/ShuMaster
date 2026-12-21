import unittest
from collections import Counter
from adapter import HERE, task, load, get, selftest, prepare, grade, LOCAL, put, reference
from pathlib import Path
from tempfile import TemporaryDirectory


class Acceptance(unittest.TestCase):
    def test_bank(self):
        rows = load(HERE / 'tasks.json')
        self.assertEqual(len(rows), len({t['id'] for t in rows}))
        self.assertEqual(len(rows), len({t['source_id'] for t in rows}))
        self.assertFalse({'WT:Backward_EnronFuse.1328','WT:Backward_EnronFuse.1933',
                          'AD:workspace/UserTask18'} & {t['source_id'] for t in rows})
        for t in rows:
            with self.subTest(tid=t['id']):
                self.assertRegex(t['id'],r'^off-[a-z0-9-]+$')
                self.assertIn(t['status'], ('ready','review'))
                result = selftest(t['id'])
                self.assertEqual(result,t['validation'])
                if t['status']=='ready':
                    self.assertEqual(result.pop('reference'),100)
                    self.assertFalse(any(result.values()))
                else:
                    self.assertIsNone(result['human'])
                    self.assertTrue(result['reference_preflight'])
        print(Counter(t['status'] for t in rows))

    def test_reference_bound_to_snapshot(self):
        tid = 'off-wb-calendar-2'
        _, files, out, g = get(task(tid))
        with TemporaryDirectory(dir=LOCAL) as td:
            p = Path(td)
            prompt = prepare(tid,p)
            self.assertNotIn(g[0]['event_id'],prompt)
            put(p,reference('WB:calendar/2',files,out,g))
            (p/'calendar_events.csv').write_bytes(b'changed')
            self.assertEqual(grade(tid,p)['score'],0)

    def test_broken_package(self):
        tid='off-we-case-atomic-833f1cf91549'
        with TemporaryDirectory(dir=LOCAL) as td:
            p=Path(td)
            prepare(tid,p)
            (p/'answer.docx').write_bytes(b'PK\x03\x04')
            self.assertEqual(grade(tid,p)['score'],0)

    def test_stripped_generator(self):
        self.assertFalse(any(n.endswith('.py') for n in get(task('off-ws-cn-388'))[1]))


if __name__=='__main__':
    unittest.main()
