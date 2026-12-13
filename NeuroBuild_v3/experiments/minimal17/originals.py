"""Digest-only comparison. No model input, IFC parser or operational records in the output."""
import sqlite3,contextlib,hashlib
from .protocol import vm,ROOT,LAB,read,write,digest

def main():
    before,after=(read(LAB/(n+'.json'))for n in ('before','after'))
    assert before['dbs']==after['dbs'] and before['user_files']==after['user_files']
    counts=dict(stored_revisions=0,candidates=0,ifc_revisions=0,candidate_matches=0,
                missing_artifacts=0,ifc_revision_matches=0)
    for name,tables in before['dbs'].items():
        if 'project_revisions' not in tables:continue
        with contextlib.closing(sqlite3.connect((ROOT/name).as_uri()+'?mode=ro',uri=True))as c:
            c.execute('pragma query_only=ON')
            c.execute('begin')
            for tbl in ('project_revisions','ifc_revisions','ifc_candidates'):
                if tbl not in tables:continue
                h=hashlib.sha256()
                for row in c.execute('SELECT * FROM '+tbl):h.update(hashlib.sha256(repr(row).encode()).digest())
                assert h.hexdigest()==tables[tbl]
            counts['stored_revisions']+=c.execute('SELECT COUNT(ifc) FROM project_revisions').fetchone()[0]
            if 'ifc_candidates' in tables:
                for rid,want in c.execute('SELECT runner_id,sha256 FROM ifc_candidates'):
                    counts['candidates']+=1
                    try:found=digest(vm.read_artifact(rid,'candidate.ifc'))
                    except FileNotFoundError:
                        counts['missing_artifacts']+=1
                        continue
                    assert found==want
                    counts['candidate_matches']+=1
                for want,blob in c.execute('SELECT a.ifc_sha256,b.ifc FROM ifc_revisions a LEFT JOIN project_revisions b USING(project_id,revision)'):
                    counts['ifc_revisions']+=1
                    assert blob and digest(blob.encode() if isinstance(blob,str) else blob)==want
                    counts['ifc_revision_matches']+=1
    write(LAB/'originals.json',counts)
    print(counts)
if __name__=='__main__':main()
