from studio.catalog.designs import TrialDesign
from studio.catalog.jobs import Job
from studio.trial.branches import evaluate_reading_branches


class TrialIneligible(ValueError):
    pass


def _eligible(trial: TrialDesign, unavailable: frozenset[str]) -> bool:
    if not unavailable.isdisjoint(trial.positions):
        return False
    branches = evaluate_reading_branches(trial, unavailable)
    return bool(branches) and all(branch.finish_positions for branch in branches)


def eligible_trials(job: Job, unavailable: frozenset[str]) -> tuple[TrialDesign, ...]:
    return tuple(trial for trial in job.trials if _eligible(trial, unavailable))


def require_eligible_trial(job: Job, choice: str, unavailable: frozenset[str]) -> TrialDesign:
    for trial in job.trials:
        if trial.name == choice:
            if _eligible(trial, unavailable):
                return trial
            raise TrialIneligible(f'{choice}无法保证实压后仍有共同补压位。')
    raise TrialIneligible(f'工单 {job.job_id} 没有试条 {choice}。')
