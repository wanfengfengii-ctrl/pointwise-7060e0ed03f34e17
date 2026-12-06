from studio.trial.permits import find_job_permit
from tests.support import WorkshopCase, job_url, occupancy, single_layout, trial, two_layouts


class TestBench(WorkshopCase):
    def test_single_layout(self):
        self.register(single_layout())
        self.assertTrue(self.page('/').matching('form', action='/job', method='get'))
        self.assertEqual(self.page(job_url('single')).choices('choice'), ['边试'])
        issued = self.issue('single', '边试')
        self.assertTrue(issued.matching('p', **{'data-action': 'trial-press'}))
        permit = issued.field('data-permit')
        self.assertEqual(self.formal(permit)['permit']['positions'], ['E'])
        self.assertEqual(self.formal(permit)['stage'], 'awaiting_reading')
        reading = self.read_trial(issued, 'A')
        self.assertEqual(reading.choices('position'), ['P'])
        signed = self.finish(reading, 'P')
        collected = self.page('/collect', {'sample': signed.field('data-sample')})
        self.assertEqual(collected.evidence(), signed.evidence())

    def test_all_eligible(self):
        definition = single_layout('all')
        definition['positions'].append('F')
        definition['trials'] = [
            trial('a', ['E'], {'甲': ('A', ['P'])}),
            trial('b', ['F'], {'甲': ('B', ['P'])}),
        ]
        self.register(definition)
        choices = self.page(job_url('all'))
        self.assertEqual(choices.choices('choice'), ['a', 'b'])
        issued = self.page('/issue', {**choices.form('/issue'), 'choice': 'b'})
        self.assertEqual(issued.field('data-choice'), 'b')
        self.assertEqual(self.formal(issued.field('data-permit'))['permit']['positions'], ['F'])
        self.assertIn('请在 F 实压', issued.source)

    def test_repeat_issue(self):
        self.register(single_layout())
        initial = self.page(job_url('single'))
        old = {**initial.form('/issue'), 'choice': '边试'}
        first = self.page('/issue', old)
        second = self.page('/issue', old)
        number = first.field('data-permit')
        self.assertEqual(second.field('data-permit'), number)
        self.assertEqual(self.page(job_url('single')).field('data-permit'), number)
        self.assertEqual(self.workshop.read(occupancy, 'single'), [('E', 'reserved', int(number))])
        read = self.read_trial(first, 'A')
        resumed = self.page('/issue', old)
        self.assertEqual(resumed.form('/finish'), read.form('/finish'))
        self.assertFalse(resumed.matching('p', **{'data-action': 'trial-press'}))

    def test_indistinguishable_left_trial(self):
        self.register(two_layouts())
        listing = self.page(job_url('two'))
        self.assertEqual(listing.choices('choice'), ['右试'])
        self.assertEqual(self.workshop.read(occupancy, 'two'), [])
        self.page('/issue', {'job': 'two', 'choice': '左试'}, status=409)
        self.assertIsNone(self.workshop.read(find_job_permit, 'two'))
        self.assertEqual(self.workshop.read(occupancy, 'two'), [])
        self.assertEqual(self.issue('two', '右试').field('data-choice'), '右试')

    def test_same_read_common(self):
        definition = two_layouts('common')
        definition['trials'] = definition['trials'][:1]
        definition['trials'][0]['effects']['乙']['finish_positions'] = ['P', 'Q']
        self.register(definition)
        issued = self.issue('common', '左试')
        reading = self.read_trial(issued, 'X')
        self.assertEqual(reading.choices('position'), ['P'])
        self.assertEqual(self.finish(reading, 'P').field('data-reading'), 'X')

    def assert_no_offer(self, definition, choice):
        self.register(definition)
        job_id = definition['job_id']
        listing = self.page(job_url(job_id))
        self.assertEqual(listing.choices('choice'), [])
        self.assertIn('无可行试条', listing.source)
        self.page('/issue', {'job': job_id, 'choice': choice}, status=409)
        self.assertEqual(self.workshop.read(occupancy, job_id), [])
        self.assertIsNone(self.workshop.read(find_job_permit, job_id))

    def test_no_eligible_trial(self):
        definition = two_layouts('blocked')
        definition['trials'] = definition['trials'][:1]
        self.assert_no_offer(definition, '左试')

    def test_trial_spend(self):
        definition = single_layout('spent')
        definition['trials'][0]['effects']['甲']['finish_positions'] = ['E']
        self.assert_no_offer(definition, '边试')

    def test_empty_finish_set(self):
        definition = two_layouts('one-bad-branch')
        definition['trials'] = definition['trials'][1:]
        definition['trials'][0]['effects']['乙']['finish_positions'] = []
        self.assert_no_offer(definition, '右试')
