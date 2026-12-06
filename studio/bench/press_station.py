"""Start one independent copy of the workshop for the shared-head exercise."""
import argparse
import json
from pathlib import Path

from studio.bench.http_server import WorkshopHTTPServer
from studio.bench.workshop import Workshop
from studio.catalog.jobs import decode_definition, register_job
from studio.press.records import register_shared_paper
from studio.trial.permits import issue_permit
from studio.trial.readings import record_reading


SAMPLE_PAPERS = {'left': ('ink', ['P', 'Q']), 'right': ('white', ['P'])}


def seed_papers(connection):
    for paper, finish_positions in SAMPLE_PAPERS.values():
        definition = {
            'job_id': paper,
            'design': '共用压头试纸',
            'layouts': ['甲'],
            'positions': ['E', *finish_positions],
            'trials': [{
                'name': '边试',
                'positions': ['E'],
                'effects': {'甲': {'reading': 'A', 'finish_positions': finish_positions}},
            }],
        }
        job = register_job(connection, decode_definition(json.dumps(definition)))
        permit = issue_permit(connection, job.job_id, '边试')
        record_reading(connection, permit.number, 'A')
        register_shared_paper(connection, job.job_id)


def make_station(db, port, *, role, head_url, seed=False, manifest=None):
    workshop = Workshop(db)
    workshop.initialize(manifest)
    if seed:
        workshop.write(seed_papers)
    server = WorkshopHTTPServer(workshop, port)
    server.station_role = role
    server.head_url = head_url
    server.shared_papers = {desk: paper for desk, (paper, _) in SAMPLE_PAPERS.items()} if seed else {}
    return server


def main():
    parser = argparse.ArgumentParser(description='启动一端校样台')
    parser.add_argument('--host', choices=['127.0.0.1'], default='127.0.0.1')
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--role', choices=['left', 'right', 'center'], default='center')
    parser.add_argument('--head-url', default='http://127.0.0.1:8090')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--seed-papers', action='store_true')
    args = parser.parse_args()
    with make_station(args.db, args.port, role=args.role, head_url=args.head_url,
                      seed=args.seed_papers, manifest=args.manifest) as server:
        print(f'http://{args.host}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
