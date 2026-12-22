from core import *
case=Core();case.setUp()
try:
 assert not a.SALES_ENABLED
 with a.db_read() as db:
    assert not any(x['sale_enabled'] for x in a.catalog_for_store(db,'BSVM'))
    assert db.execute('select count(*) from stores where layout_ready=1').fetchone()[0]==3
 with case.assertRaises(a.UserError):case.open()
 with a.db_read() as db:assert not db.execute("select count(*) from visits where status='OPEN'").fetchone()[0]
finally:case.doCleanups()
