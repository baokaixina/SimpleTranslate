from pathlib import Path
import json,tempfile,os,sys,contextlib,io,datetime as dt
from unittest.mock import patch
from email.parser import BytesParser
from email.policy import default
sys.path.insert(0,str(Path(__file__).resolve().parent))
import mr222 as p
assets=Path(sys.argv[1]).resolve()
j=p.verify(assets)
n,=p.HELD
assert n=='simple_translate-1.12.2-fabric-2.2.2.jar'
assert p.sha(j[n])=='d31764b51a75c1bef6fd29fe303ef24fc3fc3de1abd7670d6e951cba18cb77d1'
m=p.metadata(n)
assert m['loaders']==['legacy-fabric'] and m['game_versions']==['1.12.2']
assert m['environment']=='client_only' and m['dependencies']==[]
assert m['version_number']=='2.2.2-legacy-fabric-1.12.2' and m['project_id']=='FA8IDhfO'
def record(k,i):
 return dict(p.metadata(k),id=i,date_published="2026-01-01T00:00:00Z",files=[dict(filename=k,primary=True,size=len(j[k]),hashes={"sha512":p.digest(j[k])})])
done={k:f"Test{i:04}" for i,k in enumerate(sorted(j.keys()-p.EXCLUDED))}|p.CANARY
for case in ['ok','missing','wrong_hash','duplicate','old_tag','quota','missing_loader','missing_receipt','ambiguous']:
 known=done.copy()
 records=[record(k,i) for k,i in (done|p.MANUAL).items()]
 if case=='missing':records.pop()
 if case=='wrong_hash':records[0]['files'][0]['hashes']['sha512']='wrong'
 if case=='duplicate':records.append(record(n,'Exist123'))
 if case=='old_tag':records.append(record(n,'Exist123')|{'loaders':['fabric'],'version_number':'2.2.2-fabric-1.12.2'})
 if case=='quota':
  for v in records:v['date_published']=dt.datetime.now(dt.timezone.utc).isoformat()
 if case=='missing_receipt':known.pop(next(k for k in known if k not in p.CANARY))
 project=dict(id=p.PROJECT,slug='simpletranslation',status='approved',versions=[v['id'] for v in records])
 r={'/project/'+p.PROJECT:project,'/project/'+p.PROJECT+'/version':records,'/user/RBkYYJRa/projects':[project],'/tag/loader':[x for x in [dict(name=k,supported_project_types=['mod']) for k in (*p.LABEL,'legacy-fabric')] if not(case=='missing_loader' and x['name']=='legacy-fabric')],'/tag/game_version':[dict(version=k.split('-')[1],version_type='release') for k in j],'/project/fabric-api':dict(id='P7dR8mSH',slug='fabric-api',status='approved'),'/project/mixinbooter':dict(id='G1ckZuWK',slug='mixinbooter',status='approved'),'/version_file/'+p.digest(j[n])+'?algorithm=sha512':None}
 calls=[]
 def mock(path,upload=None,token=None):
  if not upload:return r[path]
  assert path=='/version'
  calls.append(path)
  body,kind=upload
  a,b=BytesParser(policy=default).parsebytes(b'Content-Type: '+kind.encode()+b'\r\n\r\n'+body).iter_parts()
  assert json.loads(a.get_payload(decode=True))==m and b.get_filename()==n and b.get_payload(decode=True)==j[n]
  if case=='ambiguous':raise TimeoutError()
  return record(n,'Final123')
 with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'MODRINTH_UPLOAD_TOKEN':'OFFLINE-ONLY','GITHUB_STEP_SUMMARY':d+'/summary'},clear=True),patch.object(p,'guard',return_value=known),patch.object(p,'api',mock),patch.object(p.time,'sleep'),patch('socket.socket.connect',side_effect=AssertionError()),contextlib.redirect_stdout(io.StringIO()):
  try:p.main(['publish',str(assets)])
  except ValueError:assert case not in ['ok','duplicate','ambiguous']
  except SystemExit:assert case=='ambiguous'
  else:assert case in ['ok','duplicate']
  assert len(calls)==int(case in ['ok','ambiguous'])
 print(case,len(calls))
