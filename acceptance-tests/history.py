"""Append-only run summaries; bounded detailed test diagnostics."""
import datetime
import json
from pathlib import Path
import time
import unittest
import uuid

class RecordedResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.started = time.monotonic()
        self.subtest_error = None
        self.recorded = False

    def record(self, test, outcome, error=None):
        self.recorded = True
        row = {'test_id': '-'.join(test._testMethodName.split('_')[1:4]),
               'outcome': outcome, 'duration_seconds': round(time.monotonic() - self.started, 6)}
        if error is not None:
            row['error_type'] = error[0].__name__
            row['details'] = self._exc_info_to_string(error, test)
        self.records.append(row)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            if self.subtest_error is None or not issubclass(err[0], test.failureException):
                self.subtest_error = err

    def stopTest(self, test):
        if self.subtest_error is not None and not self.recorded:
            outcome = 'failed' if issubclass(self.subtest_error[0], test.failureException) else 'error'
            self.record(test, outcome, self.subtest_error)
        super().stopTest(test)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.record(test, 'passed')

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.record(test, 'failed', err)

    def addError(self, test, err):
        super().addError(test, err)
        self.record(test, 'error', err)

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.record(test, 'skipped')
        self.records[-1]['reason'] = reason


def save_report(root, environment, endpoint, commit, result, keep=20, execution_id=None, host_id=None):
    root = Path(root)
    summaries, details = root / 'summaries', root / 'details'
    summaries.mkdir(parents=True, exist_ok=True)
    details.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    run_id = now.strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex
    report_id = run_id
    run_id = execution_id or run_id
    if execution_id is not None:
        for record in result.records:
            record.update(run_id=run_id, host_id=host_id)
    scope = {'environment': environment, 'endpoint': endpoint}
    previous = {}
    for path in sorted(summaries.glob('*.json'), reverse=True):
        report = json.loads(path.read_text(encoding='utf-8'))
        if any(report.get(k) != v for k, v in scope.items()):
            continue
        for row in report['tests']:
            previous.setdefault(row['test_id'], row['outcome'])
    rows = []
    for record in result.records:
        row = {k: v for k, v in record.items() if k != 'details'}
        row['previous_outcome'] = previous.get(row['test_id'])
        row['regression'] = row['previous_outcome'] == 'passed' and row['outcome'] in ('failed', 'error')
        rows.append(row)
    summary = {'schema_version': 1, 'run_id': run_id, 'report_id': report_id, 'host_id': host_id, 'completed_at': now.isoformat(),
               **scope, 'deployed_commit': commit, 'successful': result.wasSuccessful(), 'tests': rows}
    # Exclusive creation: existing runs are never overwritten.
    for folder, report in [(details, {**summary, 'tests': result.records}), (summaries, summary)]:
        with (folder / (report_id + '.json')).open('x', encoding='utf-8') as stream:
            json.dump(report, stream, indent=2)
            stream.write('\n')
    # Retention is scoped to the same environment AND endpoint.
    matching = []
    for path in sorted(details.glob('*.json'), reverse=True):
        report = json.loads(path.read_text(encoding='utf-8'))
        if all(report.get(k) == v for k, v in scope.items()):
            matching.append(path)
    for path in matching[keep:]:
        path.unlink()
    return summaries / (report_id + '.json')
