import json
from pathlib import Path

from tests.support import WorkshopCase, job_url, occupancy


def emit(case_id, input_data, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    evidence = {
        'case_id': case_id,
        'input': input_data,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': paths,
        'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))


class TestFlow(WorkshopCase):
    def test_workday(self):
        manifest = Path(__file__).resolve().parent.parent / 'samples' / 'workday.json'
        jobs = self.workshop.initialize(manifest)
        river = next(job for job in jobs if job.job_id == 'river')
        choices = self.page(job_url('river'))
        expected_choices = ['右试']
        self.assertEqual(choices.choices('choice'), expected_choices)
        self.page('/issue', {**choices.form('/issue'), 'choice': '左试'}, status=409)
        after_refusal = self.workshop.read(occupancy, 'river')
        self.assertEqual(after_refusal, [])
        issued = self.page('/issue', {**choices.form('/issue'), 'choice': '右试'})
        selected = issued.field('data-choice')
        self.assertEqual(selected, '右试')
        emit('V3', river.definition(), expected_choices, choices.choices('choice'),
             {'after_refusal': [], 'chosen': '右试'}, {'after_refusal': after_refusal, 'chosen': selected},
             ['studio/trial/branches.py', 'studio/trial/eligibility.py', 'studio/trial/permits.py',
              'studio/bench/job_page.py'], '左试同读 X，{P} 与 {Q} 的交集为空。右试两组分别留 P 和 Q。')

        fields = {**issued.form('/reading'), 'reading': 'A'}
        permit = issued.field('data-permit')
        self.assertEqual(fields['permit'], permit)
        self.assertEqual(self.app.discard_reading_reply(fields), 200)
        replay = self.page('/reading', fields)
        reopened = self.page(job_url('river'))
        expected_resume = {'permit': permit, 'reading': 'A', 'positions': ['P'], 'press': False}

        def observed(page):
            return {
                'permit': page.field('data-permit'),
                'reading': page.field('data-reading'),
                'positions': page.choices('position'),
                'press': bool(page.matching('p', **{'data-action': 'trial-press'})),
            }

        self.assertEqual(observed(replay), expected_resume)
        self.assertEqual(observed(reopened), expected_resume)
        lost_reply_usage = self.workshop.read(occupancy, 'river')
        self.assertEqual(lost_reply_usage, [('E', 'trial_used', int(permit))])
        emit('V5', {'job': 'river', 'old_form': fields}, expected_resume, observed(replay),
             {'reopened': expected_resume, 'paper': [('E', 'trial_used', int(permit))]},
             {'reopened': observed(reopened), 'paper': lost_reply_usage},
             ['studio/bench/http_server.py', 'studio/trial/readings.py', 'studio/trial/usage.py',
              'studio/bench/reading_page.py'], 'A 只相容甲，E 已实耗，纸位 P 仍可补压。重投沿用原条。')

        self.page('/reading', {**fields, 'reading': 'B'}, status=409)
        self.page('/finish', {**replay.form('/finish'), 'position': 'Q'}, status=409)
        signed = self.finish(replay, 'P')
        self.assertEqual(signed.field('data-stage'), 'signed')
        self.assertEqual(signed.field('data-position'), 'P')
        proof = self.page(job_url('river', '/review/job'))
        self.assertEqual(proof.evidence(), signed.evidence())
        self.assertEqual(self.page('/collect', proof.form('/collect')).evidence(), signed.evidence())

        definition = river.definition()
        definition['job_id'] = 'river-b'
        self.register(definition)
        b_read = self.read_trial(self.issue('river-b', '右试'), 'B')
        b_signed = self.finish(b_read, 'Q')
        sample_no = b_signed.field('data-sample')
        self.assertNotEqual(sample_no, signed.field('data-sample'))
        first = self.page('/collect', {'sample': sample_no})
        self.app.restart()
        again = self.page('/collect', first.form('/collect'))
        expected_sample = {
            'sample': sample_no, 'job': 'river-b', 'permit': b_read.field('data-permit'),
            'reading': 'B', 'position': 'Q',
        }
        self.assertEqual(first.evidence(), expected_sample)
        self.assertEqual(again.evidence(), expected_sample)
        self.assertEqual(again.field('data-trial-positions'), 'E')
        emit('V8', {'job': 'river-b', 'reading': 'B', 'chosen': 'Q'},
             expected_sample, first.evidence(), expected_sample, again.evidence(),
             ['studio/finish/acceptance.py', 'studio/finish/receipts.py', 'studio/review/origins.py',
              'studio/review/collection.py'], 'B 只相容乙，实际在 Q 补压，第一次签样的三项出处在重开后保持。')
