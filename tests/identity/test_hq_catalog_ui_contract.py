"""P0 catalog UX structural regression checks; no production data required."""
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=[];self.views=[];self.panes=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if "id" in a:self.ids.append(a["id"])
        if "data-catalog-view" in a:self.views.append(a["data-catalog-view"])
        if "data-catalog-pane" in a:self.panes.append(a["data-catalog-pane"])
def test_p0_catalog_ui_keeps_existing_workflow_ids():
    page=Page()
    page.feed((ROOT/"apps/hq-console/identity/catalog.html").read_text())
    assert len(page.ids)==len(set(page.ids))
    assert set(page.views)==set(page.panes)=={"products","sales","approvals","import"}
    assert {"records","edit","fields","record","reason","submitEdit","saleList","saleUnlist","saleForm","saleSelection","drafts","file","preview","submitExcel","rollback","knowledgeMount"}<=set(page.ids)
def test_p0_catalog_uses_original_workflow():
    js=(ROOT/"apps/hq-console/identity/catalog.js").read_text()
    for endpoint in ("/api/v1/hq/catalog","/records?","/drafts","/review","/prepare","/release-request","/sales","/excel-drafts"):
        assert endpoint in js
    assert "credentials:\"same-origin\"" in js
    assert "X-CSRF-Token" in js


def test_permanent_id_is_not_a_user_input_and_access_waits_for_server():
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]/'apps/hq-console/identity'
    html=(root/'catalog.html').read_text()
    js=(root/'catalog.js').read_text()
    css=(root/'catalog.css').read_text()
    assert 'id="record" type="hidden"' in html
    assert 'id="recordDisplay"' in html
    assert '永久编号由系统自动分配，不需要填写' in html
    assert 'record_id:kind==="create"?"":selected?.id||""' in js
    assert 'catalog-access-pending' in html and 'catalog-access-pending .catalog-pane' in css
    assert 'setAccess("ready",data)' in js
    assert 'ID_HISTORY_REQUIRED' in js


def test_operator_workflow_uses_canonical_login_and_focused_editor():
    html=(ROOT/"apps/hq-console/identity/catalog.html").read_text()
    js=(ROOT/"apps/hq-console/identity/catalog.js").read_text()
    css=(ROOT/"apps/hq-console/identity/catalog.css").read_text()
    assert 'id="catalogLoginForm"' in html and 'autocomplete="current-password"' in html
    assert '/api/v1/auth/isolated/login' in js and 'credentials:"same-origin"' in js
    assert 'catalog-work:not(.is-editing) #edit' in css
    assert 'id="kind" hidden' in html and 'id="retireAction"' in html


def test_create_button_requires_server_id_readiness():
    js=(ROOT/"apps/hq-console/identity/catalog.js").read_text()
    assert '$("newBtn").disabled=!editable||!entryReadiness.id_ready' in js
    assert 'release_verified:false' in js
