import json
import tempfile
import unittest
from pathlib import Path
from ai_extraction import configured_provider, extract, validate_items, ExtractionError
from scope_assistant import connect, create, add_note, analyze_ai, analyze_baseline, list_items, review, approve, export

NOTE = 'Build an inquiry form for event booking.\nClient must provide access to the booking calendar.'
ITEM = {'kind':'deliverable','body':'Build an event inquiry form','evidence':'Build an inquiry form for event booking.'}

class ProviderTests(unittest.TestCase):
    def test_local_default_and_remote_opt_in(self):
        self.assertEqual('ollama', configured_provider('ollama')['name'])
        with self.assertRaises(ExtractionError): configured_provider('hosted', base_url='https://example.org', model='test',token='secret')
        with self.assertRaises(ExtractionError): configured_provider('hosted', base_url='http://example.org', model='test',token='secret',allow_remote=True)
        with self.assertRaises(ExtractionError): configured_provider('ollama', base_url='http://example.org')
        cfg=configured_provider('hosted', base_url='https://example.org/v1',model='model-x',token='secret',allow_remote=True)
        self.assertEqual('https://example.org/v1/chat/completions',cfg['url'])

    def test_reject_hallucinated_evidence(self):
        wrong={'kind':'deliverable','body':'Build a payment portal','evidence':'Payment portal is required'}
        with self.assertRaises(ExtractionError): validate_items({'items':[wrong]},NOTE)

    def test_reject_malformed_and_extra_fields(self):
        for payload in ('not json', {'items':[dict(ITEM, confidence=0.9)]}, {'other':[]}, {'items':[ITEM]*21}):
            with self.subTest(payload=repr(payload)[:30]):
                with self.assertRaises(ExtractionError): validate_items(payload,NOTE)

    def test_ollama_transport_contract(self):
        def mock(url,payload,headers,timeout):
            self.assertTrue(url.endswith('/api/chat'))
            self.assertFalse(headers)
            self.assertEqual('json',payload['format'])
            self.assertEqual({'temperature':0},payload['options'])
            self.assertEqual(90,timeout)
            return {'message':{'content':json.dumps({'items':[ITEM]})}}
        actual=extract(NOTE,configured_provider('ollama'),transport=mock)
        self.assertEqual(ITEM,actual[0])

    def test_hosted_transport_contract(self):
        def mock(url,payload,headers,timeout):
            self.assertEqual('Bearer secret',headers['Authorization'])
            self.assertEqual(20,timeout)
            return {'choices':[{'message':{'content':json.dumps({'items':[ITEM]})}}]}
        cfg=configured_provider('hosted',base_url='https://example.org/v1',model='mock',token='secret',allow_remote=True)
        self.assertEqual(ITEM,extract(NOTE,cfg,transport=mock)[0])

class AiDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=connect(str(Path(self.tmp.name)/'unit.sqlite3'))
        self.pid=create(self.db,'Synthetic AH3E-style')
        add_note(self.db,self.pid,NOTE)
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def test_ai_evidence_and_existing_approval(self):
        ids=analyze_ai(self.db,self.pid,extraction_fn=lambda text,cfg:[ITEM])
        evidence=self.db.execute('SELECT quote,provider FROM ai_evidence WHERE item_id=?',(ids[0],)).fetchone()
        self.assertEqual('ollama',evidence['provider'])
        self.assertEqual(ITEM['evidence'],evidence['quote'])
        with self.assertRaises(PermissionError): export(self.db,self.pid)
        review(self.db,ids[0],'ACCEPTED','founder')
        approve(self.db,self.pid,'founder')
        self.assertIn('event inquiry',export(self.db,self.pid))
        with self.assertRaises(ValueError): analyze_ai(self.db,self.pid,extraction_fn=lambda t,c:[ITEM])
    def test_failed_extraction_no_partial_write(self):
        add_note(self.db,self.pid,'What is the deadline?')
        seen=[]
        def fail_on_second(text,cfg):
            seen.append(text)
            if len(seen)==2: raise ExtractionError('mock provider failed')
            return [ITEM]
        with self.assertRaises(ExtractionError): analyze_ai(self.db,self.pid,extraction_fn=fail_on_second)
        self.assertEqual(0,self.db.execute('SELECT COUNT(*) FROM items').fetchone()[0])
        self.assertEqual(2,self.db.execute('SELECT COUNT(*) FROM notes').fetchone()[0])
    def test_no_remote_without_consent(self):
        with self.assertRaises(ExtractionError): analyze_ai(self.db,self.pid,'hosted',base_url='https://example.org',model='mock',token='secret')
        self.assertEqual(0,self.db.execute('SELECT COUNT(*) FROM items').fetchone()[0])
    def test_list_items_includes_ai_evidence_and_rule_based_items(self):
        ai_ids=analyze_ai(self.db,self.pid,extraction_fn=lambda text,cfg:[ITEM])
        rule_ids=analyze_baseline(self.db,self.pid)
        rows=[dict(r) for r in list_items(self.db,self.pid)]
        self.assertEqual(len(ai_ids)+len(rule_ids),len(rows))
        by_id={r['id']:r for r in rows}
        self.assertEqual(ITEM['evidence'],by_id[ai_ids[0]]['evidence'])
        self.assertEqual(1,by_id[ai_ids[0]]['note_id'])
        for rid in rule_ids:
            self.assertIsNone(by_id[rid]['evidence'])

if __name__=='__main__': unittest.main()
