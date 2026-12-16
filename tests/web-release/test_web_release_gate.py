import unittest, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from web_release_gate import inspect
class H(BaseHTTPRequestHandler):
    mode='ok'
    def log_message(self,*args):pass
    def do_GET(self):
        status=200;disp=None
        if self.path=='/':
            data=b'<!doctype html><html><head><title>test</title><script src="app.mjs"></script></head><body>OK</body></html>'; typ='text/html'
            if self.mode=='text':typ='text/plain'
            if self.mode=='attachment':disp='attachment; filename=index.html'
        elif self.path=='/app.mjs':
            data=b'export const x=1';typ='text/javascript'
            if self.mode=='module-html':typ='text/html';data=b'<html>login</html>'
            if self.mode=='false-mime':data=b'<html>login</html>'
            if self.mode=='redirect':status=302
        elif self.path=='/reader.wasm':typ='application/wasm';data=b'\0asm\1\0\0\0' if self.mode!='bad-wasm' else b'bad'
        else:status=404;typ='text/plain';data=b'not found'
        self.send_response(status);self.send_header('Content-Type',typ)
        if disp:self.send_header('Content-Disposition',disp)
        if status==302:self.send_header('Location','/')
        self.end_headers();self.wfile.write(data)
class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.s=ThreadingHTTPServer(('127.0.0.1',0),H);cls.t=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.t.start();cls.url=f'http://127.0.0.1:{cls.s.server_port}/'
    @classmethod
    def tearDownClass(cls):cls.s.shutdown();cls.s.server_close();cls.t.join()
    def test_ok(self):H.mode='ok';self.assertEqual(len(inspect(self.url,[('reader.wasm','wasm')],allow_local=True)['checks']),3)
    def reject(self,mode):
        H.mode=mode
        with self.assertRaises(Exception):inspect(self.url,[('reader.wasm','wasm')],allow_local=True)
    def test_text(self):self.reject('text')
    def test_attachment(self):self.reject('attachment')
    def test_module_html(self):self.reject('module-html')
    def test_false_mime(self):self.reject('false-mime')
    def test_redirect(self):self.reject('redirect')
    def test_bad_wasm(self):self.reject('bad-wasm')
    def test_crossorigin(self):
        H.mode='ok'
        with self.assertRaises(ValueError):inspect(self.url,[('https://example.org/a.js','js')],allow_local=True)
    def test_insecure_production(self):
        with self.assertRaises(ValueError):inspect(self.url,[])
if __name__=='__main__':unittest.main(verbosity=2)
