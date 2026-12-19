#!/usr/bin/env python3
"""Manifest-driven test runner."""
import argparse, importlib.util, json, os, sys, unittest, io, time
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import run_legacy
sys.modules['run']=run_legacy
import play_legacy
sys.modules['play']=play_legacy
import test_playbook
from history import RecordedResult,redact
from contextlib import nullcontext
from fixtures import file_fixtures

# Only these file cases need automatic local, disposable fixture authorization.
FILE_FIXTURE_IDS = frozenset(f'AT-API-{n:04d}' for n in (26, *range(28,36)))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--playbook',default='all')
    p.add_argument('--test')
    p.add_argument('--url',default=os.environ.get('BRIDGE_BASE_URL'))
    p.add_argument('--host',choices=['dev','live'],default=None)
    p.add_argument('--include-live',action='store_true')
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--list',action='store_true')
    args=p.parse_args()
    catalog=json.loads((ROOT/'test-manifest.json').read_text())['tests']
    ids=[t['id'] for t in catalog]
    if len(ids)!=len(set(ids)):p.error('Duplicate test IDs')
    if args.list:
        for t in catalog:print(t['id'],t['category'],t['name'])
        return 0
    recipe_path=ROOT/'playbooks'/f'{args.playbook}.json'
    if not recipe_path.is_file():p.error('Unknown playbook')
    playbook=json.loads(recipe_path.read_text())
    mode=playbook.get('mode','list')
    if mode not in ('list','tree'):p.error('Unknown playbook mode')
    recipe=playbook.get('selection',{})
    host=args.host or playbook.get('host','dev')
    if set(recipe.get('ids',[]))-set(ids):p.error('Unknown test ID in playbook')
    selected=[t for t in catalog if t.get('enabled',True) and
        (not recipe.get('categories') or t['category'] in recipe['categories']) and
        (not recipe.get('ids') or t['id'] in recipe['ids']) and
        (not args.test or t['id']==args.test)]
    if not selected:p.error('No tests selected')
    hosts=json.loads((ROOT/'hosts-manifest.json').read_text())['hosts']
    if host=='live' and not args.include_live:
        p.error('LIVE execution requires --include-live')
    if args.url and host=='live' and not args.include_live:
        p.error('LIVE execution requires --include-live')
    target_url=(args.url or hosts[host]['url']).rstrip('/')
    if host=='dev' and target_url.rstrip('/')==hosts['live']['url'].rstrip('/'):
        p.error('LIVE endpoint cannot be used under DEV')
    run_legacy.Acceptance.url=target_url
    print(f'Host: {host} | URL: {target_url}')
    print(f"{'TEST ID':<16} {'CATEGORY':<15} {'RESULT':<9} DESCRIPTION",flush=True)
    print('-'*85,flush=True)
    records=[]; failed=False; transitions=[]; visited=set(); terminal_status='COMPLETED'
    by_id={t['id']:t for t in selected}
    if mode=='tree':
        nodes=playbook.get('nodes',{})
        current=playbook.get('start')
        if not current or current not in nodes:p.error('Tree start must be a defined node')
        for node_id,node in nodes.items():
            if node_id not in by_id:p.error('Tree node not selected: '+node_id)
            branches=node.get('branches',{})
            if not isinstance(branches,dict):p.error('Tree branches must be an object')
            for destination in list(branches.values())+[node.get('default')]:
                if destination is not None and destination not in nodes:p.error('Unknown tree destination: '+str(destination))
        queue=[];cursor=current
        while cursor is not None:
            if cursor in visited:p.error('Cycle detected in tree: '+cursor)
            visited.add(cursor);queue.append(by_id[cursor])
            # Only the current test is executed; next node is chosen after its result.
            break
    else:queue=selected
    while queue:
        t=queue.pop(0)
        file=(ROOT/t['file']).resolve()
        try:
            file.relative_to(ROOT)
        except ValueError:
            p.error('Test file escapes testing directory: '+t['file'])
        if not file.is_file():p.error('Missing test file: '+t['file'])
        if args.dry_run:
            outcome='PLANNED';duration=0;details=''
        else:
            spec=importlib.util.spec_from_file_location('case_'+t['id'].replace('-','_'),file)
            sys.path.insert(0,str(file.parent))
            try:
                mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
            finally:
                sys.path.pop(0)
            if t['category']=='acceptance':mod.Test.url=target_url
            stream=io.StringIO();start=time.monotonic()
            fixture_context = file_fixtures(target_url, mod.Test) if host == 'dev' and t['category'] == 'acceptance' and t['id'] in FILE_FIXTURE_IDS else nullcontext()
            result=None
            try:
                with fixture_context:
                    result=unittest.TextTestRunner(stream=stream,verbosity=1,resultclass=RecordedResult).run(
                        unittest.TestSuite([mod.Test(t['source_method'])]))
            except (OSError,ValueError,TypeError,KeyError) as error:
                # A fixture prerequisite or cleanup failure is a failed case, not an aborted suite.
                outcome='FAIL'
                details=redact('Fixture preparation/cleanup failed: '+str(error))
                result=None
            else:
                outcome='FAIL' if not result.wasSuccessful() else 'SKIP' if result.skipped else 'PASS'
                details=redact(stream.getvalue()) if outcome=='FAIL' else ''
                if outcome=='SKIP':
                    details=redact('; '.join(str(reason) for _,reason in result.skipped))
            duration=round(time.monotonic()-start,3)
            if outcome in ('FAIL','SKIP'):
                print('  DIAGNOSTIC:',t['id'],'status=',outcome,flush=True)
                print('  Reason:',details or 'No details provided',flush=True)
            branch_outcome=getattr(result,'branch_outcome',outcome)
            if not isinstance(branch_outcome,str) or not branch_outcome:branch_outcome=outcome
            failed|=outcome=='FAIL'
        if args.dry_run:branch_outcome='PLANNED'
        records.append(dict(id=t['id'],category=t['category'],name=t['name'],result=outcome,duration_seconds=duration,details=details,branch_outcome=branch_outcome))
        print(f"{t['id']:<16} {t['category']:<15} {outcome:<9} {t['name']}",flush=True)
        if mode=='tree' and not args.dry_run:
            node=nodes[t['id']];branches=node.get('branches',{})
            if outcome=='SKIP':
                for rule in node.get('outcome_rules',[]):
                    if rule.get('status')=='SKIP' and rule.get('reason_equals')==details:
                        branch_outcome=rule['outcome']
                        break
            matched=branch_outcome in branches
            chosen=branch_outcome if matched else ('default' if 'default' in node else None)
            next_id=branches.get(branch_outcome) if matched else node.get('default')
            if chosen is None:
                terminal_status='UNHANDLED_OUTCOME'
                failed=True
                print('  UNHANDLED_OUTCOME:',t['id'],flush=True)
                print('  Actual:',branch_outcome,'| Result:',outcome,flush=True)
                print('  Reason:',details or '(none)',flush=True)
                print('  Available branches:',', '.join(branches) or '(none)',flush=True)
                print('  Previous path:', ' -> '.join(x['test'] for x in transitions) or '(start)',flush=True)
            transitions.append({'test':t['id'],'result':outcome,'outcome':branch_outcome,
                'matched_branch':chosen,'next_test':next_id,
                'status':terminal_status if chosen is None else 'ROUTED'})
            print(f'  Outcome: {branch_outcome} | Branch: {chosen or "NONE"} | Next: {next_id or "STOP"}',flush=True)
            if next_id:
                if next_id in visited:
                    terminal_status='CYCLE_DETECTED';failed=True;break
                visited.add(next_id);queue.append(by_id[next_id])
    if not args.dry_run:
        out=ROOT/'reports';out.mkdir(exist_ok=True)
        target=out/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
        target.write_text(json.dumps(redact({'playbook':args.playbook,'host':host,'url':target_url,'tests':records,'transitions':transitions,'terminal_status':terminal_status,'unvisited_nodes':sorted(set(nodes)-visited) if mode=='tree' else []}),indent=2)+'\n')
        if mode=='tree':
            readable=target.with_suffix('.txt')
            readable.write_text('\n'.join([f"{x['test']} outcome={x['outcome']} branch={x['matched_branch']} next={x['next_test']}" for x in transitions]+[f'Status: {terminal_status}',f'Unvisited: {sorted(set(nodes)-visited)}'])+'\n')
            print('Trace:',readable)
        print('Report:',target)
    if mode=='tree' and args.dry_run:print('Tree start:',current,'| nodes:',len(nodes))
    print('Summary:',{k:sum(r['result']==k for r in records) for k in ['PASS','FAIL','SKIP','PLANNED']})
    return int(failed)
if __name__=='__main__':sys.exit(main())
