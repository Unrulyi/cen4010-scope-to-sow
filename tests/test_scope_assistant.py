import tempfile
import unittest
from pathlib import Path
from scope_assistant import connect, create, add_note, analyze_baseline, review, approve, export, add_manual_item

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=connect(str(Path(self.temp.name)/'test.db'))
        self.pid=create(self.db,'Example client')

    def tearDown(self):
        self.db.close();self.temp.cleanup()

    def test_review_gate_sources_and_export(self):
        add_note(self.db,self.pid,'Create a booking intake form.\nWhich calendar provider should be used?\nPayment checkout is out of scope.')
        ids=analyze_baseline(self.db,self.pid)
        self.assertEqual(3,len(ids))
        with self.assertRaises(PermissionError): export(self.db,self.pid)
        with self.assertRaises(ValueError): approve(self.db,self.pid,'founder')
        for i in ids: review(self.db,i,'REJECTED' if i==ids[1] else 'ACCEPTED','founder')
        approve(self.db,self.pid,'founder')
        output=export(self.db,self.pid)
        self.assertIn('Create a booking intake',output)
        self.assertIn('source: note 1',output)
        self.assertNotIn('Which calendar provider',output)

    def test_non_founder_denied(self):
        with self.assertRaises(PermissionError): add_manual_item(self.db,self.pid,'deliverable','Example','visitor')

    def test_failure_keeps_notes(self):
        add_note(self.db,self.pid,'Keep this note')
        with self.assertRaises(ValueError): add_note(self.db,self.pid,'')
        self.assertEqual(1,self.db.execute('SELECT COUNT(*) FROM notes').fetchone()[0])

    def test_open_question_blocks_approval(self):
        add_note(self.db,self.pid,'What should the integration use?')
        ids=analyze_baseline(self.db,self.pid)
        review(self.db,ids[0],'ACCEPTED','founder')
        with self.assertRaises(ValueError): approve(self.db,self.pid,'founder')

    def test_deletion_cascades(self):
        add_note(self.db,self.pid,'Build an inquiry form')
        analyze_baseline(self.db,self.pid)
        with self.db: self.db.execute('DELETE FROM projects WHERE id=?',(self.pid,))
        self.assertEqual(0,self.db.execute('SELECT COUNT(*) FROM notes').fetchone()[0])
        self.assertEqual(0,self.db.execute('SELECT COUNT(*) FROM items').fetchone()[0])

if __name__ == '__main__': unittest.main()
