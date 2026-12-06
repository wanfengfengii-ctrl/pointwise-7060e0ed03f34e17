import json
from copy import deepcopy

from studio.catalog.jobs import JobDefinitionConflict, JobNotFound, get_job
from tests.support import WorkshopCase, job_url, occupancy, single_layout, two_layouts


class TestJobs(WorkshopCase):
    def assert_invalid_preserves_existing(self, invalid):
        self.register(single_layout('existing'))
        before = self.workshop.read(get_job, 'existing')
        rejected = self.register(invalid, status=422)
        self.page(job_url(invalid['job_id']), status=404)
        self.assertEqual(self.workshop.read(get_job, 'existing'), before)
        return rejected['error']

    def test_unknown_paper_position(self):
        invalid = single_layout('bad-reference')
        invalid['positions'] = ['E']
        self.assertIn('未知纸位 P', self.assert_invalid_preserves_existing(invalid))

    def test_duplicate_position(self):
        invalid = single_layout('duplicate')
        invalid['positions'].append('P')
        self.assertIn('重复纸位 P', self.assert_invalid_preserves_existing(invalid))

    def test_empty_layouts(self):
        invalid = single_layout('empty')
        invalid['layouts'] = []
        self.assertIn('候选装版', self.assert_invalid_preserves_existing(invalid))

    def test_missing_effect(self):
        invalid = two_layouts('incomplete')
        del invalid['trials'][0]['effects']['乙']
        self.assertIn('候选装版的效果', self.assert_invalid_preserves_existing(invalid))

    def test_unknown_trial_position(self):
        invalid = single_layout('unknown-trial-position')
        invalid['trials'][0]['positions'] = ['R']
        self.assertIn('未知纸位 R', self.assert_invalid_preserves_existing(invalid))

    def write_manifest(self, definitions):
        manifest = self.path / 'manifest.json'
        manifest.write_text(json.dumps(definitions, ensure_ascii=False), encoding='utf-8')
        return manifest

    def test_repeat_intake(self):
        original = two_layouts('manifest-job')
        self.workshop.initialize(self.write_manifest([original]))
        self.register(single_layout('user-job'))
        issued = self.issue('manifest-job', '右试')
        permit = issued.field('data-permit')

        reordered = deepcopy(original)
        for name in ('layouts', 'positions', 'trials'):
            reordered[name].reverse()
        self.workshop.initialize(self.write_manifest([reordered, single_layout('new-job')]))
        self.app.restart()

        resumed = self.page(job_url('manifest-job'))
        self.assertEqual(resumed.field('data-permit'), permit)
        self.assertEqual(resumed.form('/reading'), issued.form('/reading'))
        self.assertEqual(self.workshop.read(occupancy, 'manifest-job'), [('E', 'reserved', int(permit))])
        for job_id in ('user-job', 'new-job'):
            self.assertEqual(self.page(job_url(job_id)).choices('choice'), ['边试'])

    def test_conflicting_intake(self):
        original = single_layout('original')
        self.workshop.initialize(self.write_manifest([original]))
        issued = self.issue('original', '边试')
        conflicting = {**original, 'design': '不同版样'}
        manifests = [single_layout('would-be-new'), conflicting]
        with self.assertRaises(JobDefinitionConflict):
            self.workshop.initialize(self.write_manifest(manifests))
        with self.assertRaises(JobNotFound):
            self.workshop.read(get_job, 'would-be-new')
        self.register(conflicting, status=409)
        self.assertEqual(self.workshop.read(get_job, 'original').design, original['design'])
        self.assertEqual(self.page(job_url('original')).form('/reading'), issued.form('/reading'))
