from tests.support import WorkshopCase, job_url, occupancy, two_layouts


class TestReading(WorkshopCase):
    def setUp(self):
        super().setUp()
        self.register(two_layouts())
        self.issued = self.issue('two', '右试')
        self.permit = self.issued.field('data-permit')
        self.old = self.issued.form('/reading')
        self.assertEqual(self.old, {'permit': self.permit})

    def assert_a_continuation(self, page):
        self.assertEqual(page.field('data-stage'), 'read')
        self.assertEqual(page.field('data-permit'), self.permit)
        self.assertEqual(page.field('data-reading'), 'A')
        self.assertEqual(page.choices('position'), ['P'])
        self.assertEqual(page.form('/finish'), {'permit': self.permit})
        self.assertFalse(page.matching('p', **{'data-action': 'trial-press'}))
        self.assertNotIn('/reading', page.forms)

    def test_lost_reply(self):
        self.assertEqual(self.app.discard_reading_reply({**self.old, 'reading': 'A'}), 200)
        formal = self.formal(self.permit)
        self.assertEqual((formal['stage'], formal['reading'], formal['finish_positions']), ('read', 'A', ['P']))
        self.assert_a_continuation(self.page('/reading', {**self.old, 'reading': 'A'}))
        self.assert_a_continuation(self.page(job_url('two')))
        self.assert_a_continuation(self.page(f'/trial?permit={self.permit}'))

    def test_stale_changed_read(self):
        self.read_trial(self.issued, 'A')
        refused = self.page('/reading', {**self.old, 'reading': 'B'}, status=409)
        self.assertTrue(refused.matching('p', role='alert'))
        self.assert_a_continuation(refused)
        self.assert_a_continuation(self.page(job_url('two')))
        self.assertEqual(self.formal(self.permit)['reading'], 'A')

    def test_impossible_read(self):
        refused = self.page('/reading', {**self.old, 'reading': 'X'}, status=409)
        self.assertEqual(refused.field('data-stage'), 'awaiting_reading')
        self.assertEqual(refused.form('/reading'), self.old)
        formal = self.formal(self.permit)
        self.assertIsNone(formal['reading'])
        self.assertEqual(formal['finish_positions'], [])
        self.assertEqual(self.workshop.read(occupancy, 'two'), [('E', 'reserved', int(self.permit))])
        self.assert_a_continuation(self.read_trial(self.issued, 'A'))

    def test_consume_once(self):
        self.assertEqual(self.workshop.read(occupancy, 'two'), [('E', 'reserved', int(self.permit))])
        self.assertEqual(self.app.discard_reading_reply({**self.old, 'reading': 'A'}), 200)
        consumed = [('E', 'trial_used', int(self.permit))]
        self.assertEqual(self.workshop.read(occupancy, 'two'), consumed)
        self.assert_a_continuation(self.page('/reading', {**self.old, 'reading': 'A'}))
        self.assertEqual(self.workshop.read(occupancy, 'two'), consumed)
