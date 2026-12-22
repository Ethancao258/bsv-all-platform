"""R5.3.7 housekeeping persistence, replay, scope, and rollback checks."""
import sqlite3
import concurrent.futures
from core import Core, a

class R537Operations(Core):
    def mark_dirty(self):
        enabled=a.SALES_ENABLED;a.SALES_ENABLED=True
        try:
            self.order()
            self.go('visits/transfer', source_seat_id=self.seats[0], target_seat_id=self.seats[1])
        finally:a.SALES_ENABLED=enabled

    def test_cleaning_is_store_scoped_and_persisted(self):
        self.mark_dirty()
        seat=self.seats[0]
        self.assertRaises(a.UserError,self.go,'housekeeping/clean-seat',seat_id='BSVS-SEAT-0001',confirmed=True)
        with a.db_read() as db:
            self.assertEqual(db.execute('select state from seat_cleaning where seat_id=? and store_id=?',(seat,'BSVM')).fetchone()[0],'DIRTY')
        result=self.go('housekeeping/clean-seat',seat_id=seat,confirmed=True)
        self.assertTrue(result['ok'])
        with a.db_read() as db:
            row=db.execute('select state,cleaned_at,cleaned_by from seat_cleaning where seat_id=? and store_id=?',(seat,'BSVM')).fetchone()
            self.assertEqual(row['state'],'CLEAN');self.assertTrue(row['cleaned_at']);self.assertEqual(row['cleaned_by'],'X')
            self.assertEqual(db.execute("select count(*) from audit_events where action='SEAT_CLEAN' and target_id=?",(seat,)).fetchone()[0],1)

    def test_cleaning_rejects_unresolved_payment(self):
        self.mark_dirty();seat=self.seats[0]
        with a.tx() as db:
            db.execute("insert into sqb_tx values(?,?,?,?,?,?,?,?,?,?)",('pending-test','BSVM',self.v,'X',100,'T1','PENDING',None,None,1))
        with a.db_read() as db:
            self.assertEqual(db.execute('select count(*) from sqb_tx where store=? and visit=? and state=\'PENDING\'',('BSVM',self.v)).fetchone()[0],1)
        self.assertRaises(a.UserError,self.go,'housekeeping/clean-seat',seat_id=seat,confirmed=True)
        with a.db_read() as db:
            self.assertEqual(db.execute('select state from seat_cleaning where seat_id=? and store_id=?',(seat,'BSVM')).fetchone()[0],'DIRTY')

    def test_bathroom_four_checks_replay_and_rollback(self):
        with a.db_read() as db:b=db.execute("select id from bathrooms where store_id='BSVM'").fetchone()[0]
        bad={'paper':True,'toilet':True,'sink':True}
        self.assertRaises(a.UserError,self.go,'housekeeping/clean-bathroom',bathroom_id=b,checks=bad)
        with a.db_read() as db:self.assertIsNone(db.execute('select last_clean_at from bathrooms where id=?',(b,)).fetchone()[0])
        payload={'bathroom_id':b,'checks':{'paper':True,'toilet':True,'sink':True,'floor_trash':True},'_action_id':'r537-bathroom-replay-01'}
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first,second=list(pool.map(lambda _:a.handle_action('/api/housekeeping/clean-bathroom',payload,self.actor),range(2)))
        self.assertEqual(first,second)
        with a.db_read() as db:
            stamp=db.execute('select last_clean_at from bathrooms where id=?',(b,)).fetchone()[0]
            self.assertTrue(stamp)
            self.assertEqual(db.execute('select count(*) from bathroom_checks where bathroom_id=?',(b,)).fetchone()[0],1)
        with a.tx() as db:
            db.execute("create trigger fail_bathroom_audit before insert on audit_events when NEW.action='BATHROOM_CLEAN' begin select raise(abort,'test rollback'); end")
        failed={**payload,'_action_id':'r537-bathroom-rollback-02'}
        with self.assertRaises(sqlite3.IntegrityError):a.handle_action('/api/housekeeping/clean-bathroom',failed,self.actor)
        with a.db_read() as db:
            self.assertEqual(db.execute('select last_clean_at from bathrooms where id=?',(b,)).fetchone()[0],stamp)
            self.assertEqual(db.execute('select count(*) from bathroom_checks where bathroom_id=?',(b,)).fetchone()[0],1)

if __name__=='__main__':
    import unittest
    suite=unittest.TestSuite(R537Operations(k) for k in ('test_cleaning_is_store_scoped_and_persisted','test_cleaning_rejects_unresolved_payment','test_bathroom_four_checks_replay_and_rollback'))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():raise SystemExit(1)
