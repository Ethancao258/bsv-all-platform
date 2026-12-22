import sys,tempfile,os,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent))
import guide_media as m
with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'recipes').mkdir()
    raw=b'\xff\xd8\xffsynthetic';h=hashlib.sha256(raw).hexdigest()
    (root/'recipes'/'教父配方.jpg').write_bytes(raw)
    row=dict(legal_entity_id='L',store_id='S',product_id='C000001',revision='r1',kind='recipe',
             approved=True,approval_ref='review-test',filename='教父配方.jpg',sha256=h)
    idx=root/'guide-index.json';idx.write_text(json.dumps(dict(schema='bsv.guide-media.v1',entries=[row])))
    uid=os.getuid()
    assert m.read('L','S','C000001','r1','recipe',root,uid)==(raw,'image/jpeg')
    assert m.record('L','OTHER','C000001','r1','recipe',root,uid) is None
    assert m.record('L','S','C000001','r2','recipe',root,uid) is None
    (root/'recipes'/'教父配方.jpg').write_bytes(b'bad')
    try:m.read('L','S','C000001','r1','recipe',root,uid)
    except (ValueError,FileNotFoundError):pass
    else:raise AssertionError('tampered media accepted')
print('PASS synthetic scoped media, revision and hash checks')
