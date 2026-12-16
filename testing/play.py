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
    catalog=json.loads((ROOT/'tests.json').read_text())['tests']
    ids=[t['id'] for t in catalog]
    if len(ids)!=len(set(ids)):p.error('Duplicate test IDs')
    if args.list:
        for t in catalog:print(t['id'],t['category'],t['name'])
        return 0
    recipe_path=ROOT/'playbooks'/f'{args.playbook}.json'
    if not recipe_path.is_file():p.error('Unknown playbook')
    playbook=json.loads(recipe_path.read_text())
    recipe=playbook['selection']
    host=args.host or playbook.get('host','dev')
    if set(recipe.get('ids',[]))-set(ids):p.error('Unknown test ID in playbook')
    selected=[t for t in catalog if t.get('enabled',True) and
        (not recipe.get('categories') or t['category'] in recipe['categories']) and
        (not recipe.get('ids') or t['id'] in recipe['ids']) and
        (not args.test or t['id']==args.test)]
    if not selected:p.error('No tests selected')
    hosts=json.loads((ROOT/'hosts.json').read_text())['hosts']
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
    records=[]; failed=False
    for t in selected:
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
            mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
            if t['category']=='acceptance':mod.Test.url=target_url
            stream=io.StringIO();start=time.monotonic()
            result=unittest.TextTestRunner(stream=stream,verbosity=1,resultclass=RecordedResult).run(
                unittest.TestSuite([mod.Test(t['source_method'])]))
            duration=round(time.monotonic()-start,3)
            outcome='FAIL' if not result.wasSuccessful() else 'SKIP' if result.skipped else 'PASS'
            details=redact(stream.getvalue()) if outcome=='FAIL' else ''
            failed|=outcome=='FAIL'
        records.append(dict(id=t['id'],category=t['category'],name=t['name'],result=outcome,duration_seconds=duration,details=details))
        print(f"{t['id']:<16} {t['category']:<15} {outcome:<9} {t['name']}",flush=True)
    if not args.dry_run:
        out=ROOT/'reports';out.mkdir(exist_ok=True)
        target=out/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
        target.write_text(json.dumps(redact({'playbook':args.playbook,'host':host,'url':target_url,'tests':records}),indent=2)+'\n')
        print('Report:',target)
    print('Summary:',{k:sum(r['result']==k for r in records) for k in ['PASS','FAIL','SKIP','PLANNED']})
    return int(failed)
if __name__=='__main__':sys.exit(main())
