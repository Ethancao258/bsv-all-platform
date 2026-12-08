"""Real Chromium UI paths, transport fixtures only; no production data or writes."""
import json
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import pytest
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[2]
HQ=ROOT/"apps/hq-console/identity"
STAFF=ROOT/"apps/staff-center/identity"
SHA="a"*64
SCOPE={"legal_entity_id":"fixture-legal","store_id":"fixture-store","name":"测试门店"}
INPUT={"item_type":"material","item_id":"M000001","name":"测试物料","quantity":"30","unit":"mL"}
METHOD={"inputs":[INPUT],"steps":["测试步骤一"],"glassware":"测试杯具","notes":""}
PRODUCT={"product_id":"C000001","name":"测试成品","recipe_revision_id":"fixture-r1","methods":{"standard":METHOD,"premix":None},"alternative_enabled":False,"stores":[SCOPE]}
def asset(req,path,files):
    if path not in files:return False
    file=files[path]
    req.fulfill(status=200,content_type={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8"}[file.suffix],body=file.read_text())
    return True
def respond(req,data,status=200):
    req.fulfill(status=status,content_type="application/json",body=json.dumps(data,ensure_ascii=False))
@pytest.mark.parametrize("width",[390,800,1280])
def test_staff_knowledge_search_locations_and_alternative(width):
    unavailable=True
    def route(req):
        path=urlsplit(req.request.url).path
        files={"/staff/knowledge":STAFF/"knowledge.html","/assets/style.css":STAFF/"assets/style.css","/hq-assets/knowledge-ui.js":HQ/"knowledge-ui.js","/hq-assets/knowledge-ui.css":HQ/"knowledge-ui.css"}
        if asset(req,path,files):return
        if path.endswith("/context"):return respond(req,{"stores":[SCOPE]})
        if path.endswith("/search"):
            return respond(req,{"source_sha256":SHA,"total":1,"items":[{"product_id":"C000001","name":"测试成品","english_name":"Fixture","category":"测试分类","approved":True}]})
        if path.endswith("/detail"):
            data={**PRODUCT,"approved":True,"source_sha256":SHA,"has_photo":False,"slots":[],"allergens":"","alternative_enabled":unavailable,"premix_status":"UNAVAILABLE" if unavailable else "DISABLED","methods":{"standard":{**METHOD,"inputs":[{**INPUT,"location":{"area":"测试吧台","cabinet":"测试冰箱","level":"第二层"}}]},"premix":None}}
            return respond(req,data)
        return req.fulfill(status=404,body="")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":width,"height":900})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("https://bsv-knowledge.test/**",route)
        page.goto("https://bsv-knowledge.test/staff/knowledge")
        expect(page.get_by_text("当前门店：测试门店")).to_be_visible()
        expect(page.locator(".knowledge-guide strong")).to_have_text("找产品，按标准制作")
        expect(page.locator("#knowledgeSearchHelp")).to_be_visible()
        page.get_by_role("button",name="测试成品").click()
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        expect(page.get_by_text("30 mL")).to_be_visible()
        expect(page.get_by_text("位置：测试吧台 · 测试冰箱 · 第二层",exact=True)).to_be_visible()
        expect(page.get_by_text("位置：测试吧台 · 测试冰箱 · 第二层",exact=True)).to_have_count(1)
        expect(page.get_by_role("button",name="点击查看详细位置")).to_have_count(0)
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        page.get_by_role("button",name="替代做法",exact=True).click()
        expect(page.get_by_text("本店暂未开放替代做法。请按标准做法制作。")).to_be_visible()
        page.get_by_role("button",name="返回标准做法").click()
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        unavailable=False
        page.get_by_role("button",name="核对最新制作资料").click()
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        expect(page.get_by_role("button",name="替代做法",exact=True)).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+2")
        assert not errors
        browser.close()
@pytest.mark.parametrize("width",[390,1280])
def test_manager_knowledge_method_and_location(width):
    submitted=[]
    rejected_location=False
    def route(req):
        nonlocal rejected_location
        path=urlsplit(req.request.url).path
        files={"/hq/catalog":HQ/"catalog.html","/assets/style.css":STAFF/"assets/style.css","/hq-assets/catalog.js":HQ/"catalog.js","/hq-assets/catalog.css":HQ/"catalog.css","/hq-assets/knowledge-manager.js":HQ/"knowledge-manager.js"}
        if asset(req,path,files):return
        if path.endswith("/catalog/status"):
            return respond(req,{"actor":"TRA0001","active_sha256":SHA,"activation":"PRODUCTION","counts":{"C":1},"capabilities":{"draft":True,"review":True,"release":True,"sale":False}})
        if path.endswith("/catalog/records"):
            return respond(req,{"active_sha256":SHA,"total":1,"items":[{"id":"C000001","name":"测试成品","fields":{"商品名称":"测试成品"}}],"editable_fields":["商品名称"]})
        if path.endswith("/knowledge/detail"):return respond(req,{"product":PRODUCT,"actor":"TRA0001","capabilities":{"draft":True,"review":True,"release":True}})
        if path.endswith("/knowledge/location"):return respond(req,{"revision_id":"fixture-l1","area":"旧区域","station":"","cabinet":"","level":"","drawer":"","direction":"","note":""})
        if path.endswith("/knowledge/queue"):return respond(req,{"items":[]})
        if path.endswith("/knowledge/drafts"):
            payload=req.request.post_data_json
            if payload["kind"]=="location" and not rejected_location:
                rejected_location=True
                return respond(req,{"detail":{"message":"测试校验失败，请核对后提交。"}},422)
            submitted.append(payload)
            return respond(req,{"draft_id":"draft-"+str(len(submitted)),"status":"PENDING_REVIEW"})
        return req.fulfill(status=404,body="")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":width,"height":950})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.route("https://bsv-knowledge.test/**",route)
        page.goto("https://bsv-knowledge.test/hq/catalog")
        page.locator("#records button").click()
        page.get_by_role("button",name="维护制作方法、物料位置与知识审批").click()
        mount=page.locator("#knowledgeMount")
        expect(mount.get_by_text("1. 物料与器具")).to_be_visible()
        expect(mount.locator(".km-guide strong")).to_have_text("维护各已授权门店共用的标准做法")
        expect(mount.get_by_label("数量",exact=True)).to_have_attribute("aria-describedby",__import__("re").compile("km-hint-"))
        expect(mount.get_by_text("填写实际每份用量，例如30；器具按实际需要填写。")).to_be_visible()
        mount.get_by_role("button",name="替代做法",exact=True).click()
        mount.get_by_role("checkbox",name="开放替代做法").check()
        mount.get_by_role("button",name="检查并提交制作标准").click()
        expect(mount.get_by_text("开启替代做法前，请先填写替代制作步骤。")).to_be_visible()
        assert not submitted
        mount.get_by_role("button",name="增加一个步骤").click()
        mount.get_by_label("第 1 步").fill("测试替代步骤")
        mount.get_by_role("button",name="检查并提交制作标准").click()
        dialog=page.locator(".km-dialog")
        dialog.get_by_label("修改理由（至少8个字）").fill("本次测试替代制作标准")
        dialog.get_by_role("button",name="确认提交").click()
        expect(mount.get_by_text("已提交，等待独立审核")).to_be_visible()
        assert submitted[0]["methods"]["premix"]["steps"]==["测试替代步骤"]
        assert submitted[0]["alternative_enabled"] is True
        mount.get_by_role("button",name="门店位置",exact=True).click()
        mount.get_by_role("button",name="测试物料",exact=True).click()
        mount.get_by_label("区域",exact=True).fill("新区域")
        mount.get_by_role("button",name="检查并提交本店位置").click()
        dialog=page.locator(".km-dialog")
        dialog.get_by_label("修改理由（至少8个字）").fill("本次测试实际物品位置")
        dialog.get_by_role("button",name="确认提交").click()
        expect(mount.get_by_text("测试校验失败，请核对后提交。")).to_be_visible()
        expect(mount.get_by_label("区域",exact=True)).to_have_value("新区域")
        expect(mount.get_by_label("区域",exact=True)).to_be_enabled()
        assert len(submitted)==1
        mount.get_by_role("button",name="检查并提交本店位置").click()
        dialog=page.locator(".km-dialog")
        dialog.get_by_label("修改理由（至少8个字）").fill("本次测试实际物品位置")
        dialog.get_by_role("button",name="确认提交").click()
        expect(mount.get_by_text("已提交，等待独立审核")).to_be_visible()
        assert len(submitted)==2 and submitted[1]["store_id"]==SCOPE["store_id"] and submitted[1]["item_id"]==INPUT["item_id"]
        assert submitted[1]["location"]["area"]=="新区域"
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+2")
        assert not errors
        browser.close()


def test_multiple_store_selection_and_fresh_premix():
    other={**SCOPE,"store_id":"fixture-other","name":"另一测试门店"}
    scopes=[SCOPE,other]
    searches=[]
    detail_calls=[]
    valid=True
    def route(req):
        url=urlsplit(req.request.url);path=url.path;params=parse_qs(url.query)
        files={"/staff/knowledge":STAFF/"knowledge.html","/assets/style.css":STAFF/"assets/style.css","/hq-assets/knowledge-ui.js":HQ/"knowledge-ui.js","/hq-assets/knowledge-ui.css":HQ/"knowledge-ui.css"}
        if asset(req,path,files):return
        if path.endswith("/context"):return respond(req,{"stores":scopes})
        if path.endswith("/search"):
            searches.append(params["store_id"][0])
            return respond(req,{"source_sha256":SHA,"total":1,"items":[{"product_id":"C000001","name":"测试成品","approved":True}]})
        if path.endswith("/detail"):
            detail_calls.append(params["store_id"][0])
            data={**PRODUCT,"approved":True,"source_sha256":SHA,"has_photo":False,"slots":[],"allergens":"","alternative_enabled":True,"premix_status":"READY" if valid else "UNAVAILABLE","methods":{"standard":METHOD,"premix":{**METHOD,"steps":["仅在有效时可见"]} if valid else None}}
            return respond(req,data)
        return req.fulfill(status=404,body="")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":390,"height":850})
        page.route("https://bsv-knowledge.test/**",route)
        page.goto("https://bsv-knowledge.test/staff/knowledge")
        expect(page.get_by_text("先选择你现在工作的门店，避免查到其他店的物料位置。")).to_be_visible()
        assert not searches
        page.locator("#knowledgeStore").select_option("1")
        page.get_by_role("button",name="测试成品").click()
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        assert searches==["fixture-other"] and detail_calls==["fixture-other"]
        expect(page.locator(".knowledge-current-store")).to_contain_text("当前门店：另一测试门店")
        expect(page.get_by_text("物料位置 · 另一测试门店",exact=True)).to_be_visible()
        valid=False
        page.get_by_role("button",name="替代做法",exact=True).click()
        expect(page.get_by_text("本店暂未开放替代做法。请按标准做法制作。")).to_be_visible()
        assert detail_calls==["fixture-other","fixture-other"]
        expect(page.get_by_text("仅在有效时可见")).to_have_count(0)
        page.get_by_role("button",name="切换门店").click()
        page.get_by_role("button",name="测试门店",exact=True).click()
        expect(page.locator(".knowledge-current-store")).to_contain_text("当前门店：测试门店")
        expect(page.get_by_text("物料位置 · 测试门店",exact=True)).to_be_visible()
        expect(page.get_by_text("物料位置 · 另一测试门店",exact=True)).to_have_count(0)
        assert detail_calls[-1]=="fixture-store"
        expect(page.get_by_role("button",name="标准做法",exact=True)).to_have_attribute("aria-pressed","true")
        browser.close()


def test_staff_legacy_deep_link_requires_explicit_store_and_keeps_product():
    other={**SCOPE,"store_id":"fixture-other","name":"另一测试门店"}
    calls=[]
    def route(req):
        url=urlsplit(req.request.url);path=url.path;params=parse_qs(url.query)
        files={"/recipes/":STAFF/"knowledge.html","/assets/style.css":STAFF/"assets/style.css","/hq-assets/knowledge-ui.js":HQ/"knowledge-ui.js","/hq-assets/knowledge-ui.css":HQ/"knowledge-ui.css"}
        if asset(req,path,files):return
        if path.endswith("/context"):return respond(req,{"stores":[SCOPE,other]})
        if path.endswith("/detail"):
            calls.append((params["store_id"][0],params["product_id"][0]))
            return respond(req,{**PRODUCT,"approved":True,"slots":[],"has_photo":False})
        return req.fulfill(status=404,body="")
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":320,"height":800})
        page.route("https://bsv-knowledge.test/**",route)
        page.goto("https://bsv-knowledge.test/recipes/?id=C000001&store=fixture-other")
        expect(page.get_by_text("先选择你现在工作的门店，避免查到其他店的物料位置。")).to_be_visible()
        assert calls==[]
        page.get_by_role("button",name="测试门店",exact=True).click()
        expect(page.get_by_text("测试步骤一")).to_be_visible()
        assert calls==[("fixture-store","C000001")]
        expect(page.locator(".knowledge-current-store")).to_contain_text("当前门店：测试门店")
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+2")
        browser.close()
