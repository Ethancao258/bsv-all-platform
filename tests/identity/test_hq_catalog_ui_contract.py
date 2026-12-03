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
