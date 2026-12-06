from studio.finish.impressions import get_impression
from studio.finish.receipts import find_job_receipt
from tests.support import WorkshopCase, job_url, occupancy, two_layouts


class TestFinish(WorkshopCase):
    def ready(self, job_id, reading):
        self.register(two_layouts(job_id))
        issued = self.issue(job_id, '右试')
        return self.read_trial(issued, reading)

    def assert_unsigned(self, job_id, permit):
        self.assertIsNone(self.workshop.read(find_job_receipt, job_id))
        self.assertIsNone(self.workshop.read(get_impression, int(permit)))

    def test_wrong_position(self):
        page = self.ready('a', 'A')
        permit = page.field('data-permit')
        wrong = self.page('/finish', {**page.form('/finish'), 'position': 'Q'}, status=409)
        self.assertEqual(wrong.choices('position'), ['P'])
        self.assert_unsigned('a', permit)
        self.assertEqual(self.workshop.read(occupancy, 'a'), [('E', 'trial_used', int(permit))])

    def test_before_read(self):
        self.register(two_layouts())
        issued = self.issue('two', '右试')
        permit = issued.field('data-permit')
        refused = self.page('/finish', {'permit': permit, 'position': 'P'}, status=409)
        self.assertEqual(refused.field('data-stage'), 'awaiting_reading')
        self.assert_unsigned('two', permit)
        self.assertEqual(self.workshop.read(occupancy, 'two'), [('E', 'reserved', int(permit))])

    def test_read_branches(self):
        samples = set()
        permits = set()
        for reading, good, bad in [('A', 'P', 'Q'), ('B', 'Q', 'P')]:
            with self.subTest(reading=reading):
                job_id = 'read-' + reading
                page = self.ready(job_id, reading)
                self.assertEqual(page.choices('position'), [good])
                permit = page.field('data-permit')
                self.page('/finish', {**page.form('/finish'), 'position': bad}, status=409)
                self.assert_unsigned(job_id, permit)
                result = self.finish(page, good)
                sample = result.field('data-sample')
                self.assertEqual(result.evidence(), {
                    'sample': sample, 'job': job_id, 'permit': permit, 'reading': reading, 'position': good,
                })
                samples.add(sample)
                permits.add(permit)
        self.assertEqual(len(samples), 2)
        self.assertEqual(len(permits), 2)

    def test_sign_once(self):
        reading = self.ready('a', 'A')
        old = reading.form('/finish')
        self.page('/finish', {**old, 'position': 'Q'}, status=409)
        signed = self.finish(reading, 'P')
        expected = signed.evidence()
        duplicate = self.page('/finish', {**old, 'position': 'P'})
        self.assertEqual(duplicate.evidence(), expected)
        rejected = self.page('/finish', {**old, 'position': 'Q'}, status=409)
        self.assertEqual(rejected.evidence(), expected)
        reopened = self.page(job_url('a'))
        self.assertEqual(reopened.evidence(), expected)
        self.assertNotIn('/finish', reopened.forms)
        permit = int(expected['permit'])
        self.assertEqual(self.workshop.read(occupancy, 'a'), [
            ('E', 'trial_used', permit), ('P', 'finish_used', permit),
        ])
        self.assertEqual(self.workshop.read(get_impression, permit).position, 'P')
