import base64,hashlib,json,os,tempfile,unittest
from pathlib import Path
from test_deploy import Fixture,m
from file_access import Files,MAX_FILE_BYTES

class FileTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.files=Files(self.root)
 def test_create_read_update(self):
  self.files.write({'path':'hello.txt','content':'OlÃ¡','create':True});read=self.files.read('hello.txt');self.assertEqual(base64.b64decode(read['content']).decode(),'OlÃ¡')
  self.files.write({'path':'hello.txt','content':'Updated','expected_sha256':read['sha256']});self.assertEqual((self.root/'hello.txt').read_text(),'Updated')
 def test_stale_write_preserves_newer_content(self):
  p=self.root/'a';p.write_text('old');read=self.files.read('a');p.write_text('newer')
  with self.assertRaises(ValueError):self.files.write({'path':'a','content':'overwrite','expected_sha256':read['sha256']})
  self.assertEqual(p.read_text(),'newer')
 def test_existing_file_requires_hash(self):
  (self.root/'a').write_text('keep')
  with self.assertRaises(ValueError):self.files.write({'path':'a','content':'bad'})
 def test_create_never_overwrites(self):
  (self.root/'a').write_text('keep')
  with self.assertRaises(ValueError):self.files.write({'path':'a','content':'bad','create':True})
  self.assertEqual((self.root/'a').read_text(),'keep')
 def test_binary_round_trip(self):
  blob=b'\x00\xff\x01';self.files.write({'path':'binary','encoding':'base64','content':base64.b64encode(blob).decode(),'create':True});self.assertEqual(base64.b64decode(self.files.read('binary')['content']),blob)
 def test_invalid_base64(self):
  with self.assertRaises(ValueError):self.files.write({'path':'binary','encoding':'base64','content':'!!!','create':True})
 def test_size_limits(self):
  with self.assertRaises(ValueError):self.files.write({'path':'large','content':'a'*(MAX_FILE_BYTES+1),'create':True})
  (self.root/'large').write_bytes(b'a'*(MAX_FILE_BYTES+1))
  with self.assertRaises(ValueError):self.files.read('large')
 def test_paths_cannot_escape_or_touch_runtime(self):
  for path in ('../outside','/etc/passwd','x/../../a','.git/config','var/config/instance.json','secrets/token','.env','.env.local','x/.env','a\\b','a//b','a/./b'):
   with self.assertRaises(ValueError):self.files.read(path)
 def test_symlink_read_write_and_parent_blocked(self):
  with tempfile.TemporaryDirectory() as external:
   outside=Path(external);(outside/'secret').write_text('keep');(self.root/'link').symlink_to(outside,target_is_directory=True);(self.root/'file').symlink_to(outside/'secret')
   for path in ('link/secret','file'):
    with self.assertRaises((ValueError,OSError)):self.files.read(path)
    with self.assertRaises((ValueError,OSError)):self.files.write({'path':path,'content':'bad','expected_sha256':hashlib.sha256(b'keep').hexdigest()})
   self.assertEqual((outside/'secret').read_text(),'keep')
 def test_hardlink_cannot_read_or_modify_external_file(self):
  with tempfile.TemporaryDirectory() as external:
   p=Path(external)/'secret';p.write_text('keep');os.link(p,self.root/'hard')
   with self.assertRaises(ValueError):self.files.read('hard')
   with self.assertRaises(ValueError):self.files.write({'path':'hard','content':'bad','expected_sha256':hashlib.sha256(b'keep').hexdigest()})
   self.assertEqual(p.read_text(),'keep')
 def test_scan_filters_runtime_and_pages(self):
  (self.root/'var').mkdir();(self.root/'var/token').write_text('secret');(self.root/'.git').mkdir();(self.root/'.env').write_text('secret')
  for name in ('a','b','c'):(self.root/name).write_text(name)
  first=self.files.list('',True,0,2);second=self.files.list('',True,first['next_offset'],2)
  self.assertEqual([x['path'] for x in first['entries']+second['entries']],['a','b','c'])
 def test_literal_search_and_new_directory(self):
  self.files.mkdir('folder');self.files.write({'path':'folder/a','content':'one\nOlÃ¡ literal.*\n','create':True})
  result=self.files.search('','literal.*');self.assertEqual(result['matches'][0]['line'],2)
 def test_write_preserves_execute_permissions(self):
  p=self.root/'script';p.write_text('old');p.chmod(0o755);read=self.files.read('script');self.files.write({'path':'script','content':'new','expected_sha256':read['sha256']});self.assertEqual(p.stat().st_mode&0o777,0o755)

class GitAuthoringTests(Fixture):
 def review(self,content='hello'):
  (self.repos['dev']/'new.txt').write_text(content);return self.managers['dev'].snapshot(['new.txt'])
 def commit_request(self,review,**kw):
  return self.wait('dev','commit',paths=['new.txt'],message='Add a source file',author={'name':'Test User','email':'test@example.invalid'},expected_head=review['head'],expected_snapshot=review['snapshot'],**kw)
 def test_edit_review_commit_push_to_origin(self):
  review=self.review();job=self.commit_request(review);self.assertEqual(job['state'],'succeeded',job)
  self.assertEqual(self.cmd('git','-C',str(self.repos['dev']),'show','HEAD:new.txt'),'hello')
  pushed=self.wait('dev','push',expected_head=job['commit']);self.assertEqual(pushed['state'],'succeeded',pushed)
  self.assertEqual(self.cmd('git','--git-dir',str(self.origin),'rev-parse','refs/heads/'+self.managers['dev'].config['branch']),job['commit'])
  self.assertEqual(self.head('live'),self.initial)
 def test_stale_review_cannot_commit(self):
  review=self.review();(self.repos['dev']/'new.txt').write_text('changed');job=self.commit_request(review);self.assertEqual(job['state'],'failed');self.assertEqual(self.head('dev'),self.initial)
 def test_unrelated_staged_change_cannot_be_committed(self):
  (self.repos['dev']/'other.txt').write_text('keep staged');self.cmd('git','-C',str(self.repos['dev']),'add','other.txt')
  job=self.commit_request(self.review());self.assertEqual(job['state'],'failed');self.assertIn('Other staged',job['error'])
 def test_push_refuses_changed_head(self):
  job=self.wait('dev','push',expected_head='0'*40);self.assertEqual(job['state'],'failed')
 def test_protected_paths_cannot_be_selected(self):
  for path in ('.git/config','var/config/instance.json','../live/file'):
   with self.assertRaises(ValueError):self.managers['dev'].snapshot([path])
 def test_symlink_file_cannot_be_committed(self):
  (self.repos['dev']/'link').symlink_to('/etc/passwd')
  with self.assertRaises(ValueError):self.managers['dev'].snapshot(['link'])
 def test_author_is_required_before_staging(self):
  review=self.review();job=self.wait('dev','commit',paths=['new.txt'],message='Add',expected_head=review['head'],expected_snapshot=review['snapshot']);self.assertEqual(job['state'],'failed');self.assertEqual(self.cmd('git','-C',str(self.repos['dev']),'diff','--cached','--name-only'),'')
 def test_non_fast_forward_push_is_rejected(self):
  reviewed=self.review();commit=self.commit_request(reviewed);self.assertEqual(commit['state'],'succeeded')
  self.commit('Upstream changed','echo changed\n');pushed=self.wait('dev','push',expected_head=commit['commit']);self.assertEqual(pushed['state'],'failed')
 def test_content_changed_during_staging_is_not_committed(self):
  review=self.review();manager=self.managers['dev'];original=manager.git
  def racing_git(*args):
   if args and args[0]=='add':(self.repos['dev']/'new.txt').write_text('not reviewed')
   return original(*args)
  manager.git=racing_git
  job=self.commit_request(review);self.assertEqual(job['state'],'failed');self.assertIn('while staging',job['error']);self.assertEqual(self.head('dev'),self.initial)
 def test_diff_for_new_file_includes_content_version(self):
  review=self.review('new content');self.assertEqual(review['file_versions']['new.txt'],hashlib.sha256(b'new content').hexdigest())
 def test_deployment_profile_denies_authoring_and_test(self):
  manager=self.managers['live'];manager.permissions=frozenset(m.DEPLOYMENT_ACTIONS)
  for action in ('test','diff','git_status','commit','push','read','write'):
   with self.assertRaises(ValueError):manager.request({'action':action})
 def test_live_install_runs_own_tests_internally(self):
  manager=self.managers['live'];manager.permissions=frozenset(m.DEPLOYMENT_ACTIONS);manager.config['auto_test_install']=True
  commit=self.commit('update','echo Live > installed\n');self.assertEqual(self.wait('live','pull')['state'],'succeeded');manager.worker_revision=commit;job=self.wait('live','install',commit=commit)
  self.assertEqual(job['state'],'succeeded',job);self.assertEqual(self.head('dev'),self.initial)

class RegistryPermissionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
 def registry(self,permissions):
  config={'permissions':list(permissions),'environment':'local','project_root':str(self.root),'api_url':'http://example.invalid/','projects':{'blacksheep-bridge':{'repository':str(self.root/'blacksheep-bridge'),'origin':'example','branch':'main','installer':'install-bridge.sh'}}}
  return m.Registry(config,self.root/'state')
 def test_deployment_denies_every_file_action(self):
  registry=self.registry(m.DEPLOYMENT_ACTIONS)
  for action in m.FILE_ACTIONS:
   with self.assertRaises(ValueError):registry.request({'action':action,'path':'anything'})
 def test_root_listing_covers_project_folders(self):
  (self.root/'blacksheep-bridge').mkdir();(self.root/'speakify').mkdir();registry=self.registry(m.AUTHORING_ACTIONS)
  names={entry['path'] for entry in registry.request({'action':'list'})['entries']};self.assertTrue({'blacksheep-bridge','speakify'}<=names)
 def test_registry_write_and_read(self):
  registry=self.registry(m.AUTHORING_ACTIONS);registry.request({'action':'write','path':'hello','content':'ok','create':True});reply=registry.request({'action':'read','path':'hello'});self.assertEqual(base64.b64decode(reply['content']),b'ok')
 def test_unknown_project_is_rejected(self):
  registry=self.registry(m.AUTHORING_ACTIONS)
  with self.assertRaises(ValueError):registry.request({'action':'read','project':'outside','path':'file'})
 def test_permissions_are_exposed_without_peer_environment(self):
  reply=self.registry(m.DEPLOYMENT_ACTIONS).request({'action':'projects'});self.assertEqual(reply['projects'][0]['actions'],['clone_repository','https_activate','install','pull','status'])

if __name__=='__main__':unittest.main()
