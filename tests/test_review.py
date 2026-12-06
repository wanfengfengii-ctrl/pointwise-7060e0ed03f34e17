from tests.support import WorkshopCase, collection_numbers, job_url, two_layouts


class TestReview(WorkshopCase):
    def ready(self, *, both_positions=False):
        definition = two_layouts()
        if both_positions:
            definition['trials'][1]['effects']['乙']['finish_positions'] = ['P', 'Q']
        self.register(definition)
        return self.read_trial(self.issue('two', '右试'), 'B')

    def test_sample_collection(self):
        read = self.ready()
        signed = self.finish(read, 'Q')
        sample = signed.field('data-sample')
        expected = {
            'sample': sample, 'job': 'two', 'permit': read.field('data-permit'), 'reading': 'B', 'position': 'Q',
        }
        self.assertEqual(self.workshop.read(collection_numbers), [])
        first = self.page('/collect', {'sample': sample})
        second = self.page('/collect', first.form('/collect'))
        self.assertEqual(first.evidence(), expected)
        self.assertEqual(second.evidence(), expected)
        self.assertEqual(first.field('data-stage'), 'collected')
        self.assertEqual(second.field('data-trial-positions'), 'E')
        self.assertEqual(self.workshop.read(collection_numbers), [int(sample)])

    def test_pending_after_read(self):
        read = self.ready()
        review_path = job_url('two', '/review/job')
        inbox = self.page('/review')
        self.assertTrue(inbox.matching('li', **{'data-job': 'two', 'data-stage': 'read'}))
        self.assertFalse(inbox.matching('li', **{'data-job': 'two', 'data-stage': 'signed'}))
        pending = self.page(review_path)
        self.assertEqual(pending.field('data-stage'), 'read')
        self.assertIsNone(pending.field('data-sample'))
        signed = self.finish(read, 'Q')
        inbox = self.page('/review')
        self.assertTrue(inbox.matching('li', **{'data-job': 'two', 'data-stage': 'signed'}))
        self.assertFalse(inbox.matching('li', **{'data-job': 'two', 'data-stage': 'read'}))
        self.assertEqual(self.page(review_path).evidence(), signed.evidence())

    def test_actual_position_origin(self):
        read = self.ready(both_positions=True)
        self.assertEqual(read.choices('position'), ['P', 'Q'])
        signed = self.finish(read, 'Q')
        review = self.page(job_url('two', '/review/job'))
        collected = self.page('/collect', review.form('/collect'))
        self.assertEqual(signed.field('data-position'), 'Q')
        for proof in (review, collected):
            self.assertEqual(proof.evidence(), signed.evidence())
            self.assertEqual(proof.field('data-choice'), '右试')
            self.assertEqual(proof.field('data-trial-positions'), 'E')
        self.assertEqual(self.formal(read.field('data-permit'))['finish_positions'], ['P', 'Q'])

    def test_unknown_sample(self):
        signed = self.finish(self.ready(), 'Q')
        sample = signed.field('data-sample')
        self.page('/collect', {'sample': sample})
        before = self.workshop.read(collection_numbers)
        self.page('/collect', {'sample': '999999'}, status=404)
        self.assertEqual(self.workshop.read(collection_numbers), before)
        self.page(job_url('unknown', '/review/job'), status=404)

    def test_disk_reopen(self):
        signed = self.finish(self.ready(), 'Q')
        sample = signed.field('data-sample')
        first = self.page('/collect', {'sample': sample})
        self.app.restart()
        after = self.page('/collect', {'sample': sample})
        self.assertEqual(after.evidence(), first.evidence())
        self.assertEqual(after.field('data-stage'), 'collected')
        self.assertEqual(after.field('data-trial-positions'), 'E')
        self.assertEqual(self.workshop.read(collection_numbers), [int(sample)])
