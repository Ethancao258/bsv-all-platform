"""Exercise the existing catalog UI using synthetic transport fixtures only.
No host changes, no alternate application, no production data.
"""
import json
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[2]
WEB=ROOT/"apps/hq-console/identity"
SHA="a"*64
@pytest.mark.parametrize("width",[390,800,1280])
def test_catalog_operator_workflow(width):
    submitted=[]
    sale_available=False
    lost_first=True
    authorized=False
    product={"id":"C000001","name":"测试成品","fields":{"商品名称":"测试成品","英文名称":"Fixture","配方文字":"原标准","产品故事":"原故事","标注售价":"100"}}
    store={"id":"T000001","name":"测试店","fields":{"门店ID":"BSVT"}}
    quote={"id":"Q000001","name":"测试报价","fields":{"报价名称":"测试报价","门店ID":"BSVS","商品ID":"C000001","核准售价":"100","币种":"CNY"}}
    def route(req):
        nonlocal lost_first,authorized
        from urllib.parse import urlsplit,parse_qs
        url=urlsplit(req.request.url);path=url.path
        def respond(value,status=200):
            req.fulfill(status=status,content_type="application/json",body=json.dumps(value,ensure_ascii=False))
        assets={"/hq/catalog":"catalog.html","/hq-assets/catalog.js":"catalog.js","/hq-assets/catalog.css":"catalog.css","/hq-assets/knowledge-manager.js":"knowledge-manager.js"}
        if path in assets:
            file=WEB/assets[path]
            req.fulfill(status=200,content_type={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8"}[file.suffix],body=file.read_text());return
        if path=="/assets/style.css":
            file=ROOT/"apps/staff-center/identity/assets/style.css"
            req.fulfill(status=200,content_type="text/css; charset=utf-8",body=file.read_text());return
        if path=="/api/v1/auth/session":
            return respond({"authenticated":True,"linked":True,"tr_code":"TR-FIXTURE" if authorized else "TRA0005"})
        if path=="/api/v1/auth/isolated/login":
            payload=req.request.post_data_json
            if payload["password"]=="fixture-origin-error":
                return respond({"error":{"code":"BAD_ORIGIN","message":"Origin rejected"}},403)
            assert payload=={"username":"fixture-reviewer","password":"fixture-password"}
            authorized=True
            return respond({"authenticated":True})
        if path.endswith("/status") and not authorized:return respond({"error":{"code":"FORBIDDEN","message":"Not authorized for this action/scope"}},403)
        if path.endswith("/status"):return respond({"actor":"TR-FIXTURE","active_sha256":SHA,"activation":"PRODUCTION","entry_readiness":{"id_ready":True,"recalculator_configured":True,"release_verified":False},"counts":{"C":1,"T":1,"Q":1},"capabilities":{"draft":True,"review":True,"release":True,"sale":True}})
        if path.endswith("/records"):
            domain=parse_qs(url.query).get("domain",["C"])[0]
            items={"C":[product],"T":[store],"Q":[quote]}.get(domain,[])
            return respond({"active_sha256":SHA,"items":items,"total":len(items),"editable_fields":list(items[0]["fields"]) if items and domain!="T" else []})
        if path.endswith("/menu-copy-preview"):
            payload=req.request.post_data_json
            assert authorized and payload=={"record_id":"C000001","baseline_sha256":SHA,"fields":{"产品故事":"新顾客文案"}}
            return respond({"status":"PREVIEW_ONLY","item":{"product_id":"C000001","name":"测试成品","story":"新顾客文案"}})
        if path.endswith("/product-workflow"):
            return respond({"active_sha256":SHA,"items":[]})
        if path.endswith("/product-public-readback"):
            return respond({"observed_at":"fixture","item":{"name":"测试成品","story":"公开旧介绍","reference_price":{"amount":88,"currency":"CNY"}}})
        if path.endswith("/product-links"):
            return respond({"active_sha256":SHA,"items":[{"bundle_id":"K000001","name":"测试关联套餐","slot_name":"任选一杯","quantity":"1","candidate_id":"C000001"}],"unresolved_slots":1})
        if path.endswith("/sales"):
            if not sale_available:return respond({"detail":{"message":"测试销售错误"}},503)
            return respond({"raw_sha256":SHA,"sale_release_id":"fixture","pending_release_id":None,"items":[{"id":"C000001","name":"测试成品","price_cents":10000,"listed":True,"changed":True,"approved_name":"原核准名称","approved_price_cents":8800}]})
        if path.endswith("/drafts"):
            if req.request.method=="POST":
                payload=req.request.post_data_json
                if lost_first:
                    lost_first=False
                    submitted.append(payload)
                    return req.abort("failed")
                if submitted and payload.get("request_id")==submitted[-1].get("request_id"):
                    assert payload==submitted[-1]
                else:
                    submitted.append(payload)
                return respond({"id":"test-draft-"+str(len(submitted)),**({"record_id":"C000002"} if payload["kind"]=="create" else {})})
            return respond({"items":[]})
        return req.fulfill(status=404,body="")
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        page=browser.new_page(viewport={"width":width,"height":900})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("dialog",lambda d:d.accept())
        page.route("https://bsv-ux.test/**",route)
        page.goto("https://bsv-ux.test/hq/catalog")
        expect(page.locator("#catalogCurrentIdentity")).to_contain_text("TRA0005")
        expect(page.locator("#productToolbar")).not_to_be_visible()
        expect(page.locator("#recovery")).not_to_be_visible()
        expect(page.locator("#publicationState")).not_to_be_visible()
        page.locator("#catalogUsername").fill("fixture-reviewer")
        page.locator("#catalogPassword").fill("fixture-origin-error")
        page.locator("#catalogLoginSubmit").click()
        expect(page.locator("#catalogLoginMessage")).to_contain_text("BAD_ORIGIN")
        expect(page.locator("#catalogPassword")).to_have_value("")
        page.locator("#catalogPassword").fill("fixture-password")
        page.locator("#catalogLoginSubmit").click()
        expect(page.locator("#catalogRoleTitle")).to_have_text("管理员模式")
        expect(page.locator("#records")).to_contain_text("测试成品")
        expect(page.locator("#saleState")).to_contain_text("测试销售错误")
        page.locator("#records button").click()
        expect(page.locator("#editTitle")).to_have_text("测试成品")
        expect(page.locator("#productWorkspace")).to_contain_text("C000001")
        expect(page.locator("#workspaceLinks")).to_contain_text("测试关联套餐")
        expect(page.locator("#workspaceFacts")).to_contain_text("¥100")
        expect(page.locator("#workspaceFacts")).to_contain_text("暂不可核验")
        page.locator("#workspacePublicCheck").click()
        expect(page.locator("#workspacePublicResult")).to_contain_text("公开旧介绍")
        expect(page.locator("#workspacePublicResult")).to_contain_text("88")
        page.locator("#workspaceTasks").get_by_role("button",name="价格与销售",exact=False).click()
        expect(page.locator('[data-field="标注售价"]')).to_be_visible()
        expect(page.locator("#editorHelp strong")).to_have_text("选择需要修改的分类")
        expect(page.locator("#editorHelp small")).to_be_visible()
        page.get_by_role("button",name="顾客菜单资料",exact=True).click()
        expect(page.locator("#upmGroupTitle")).to_have_text("修改顾客能看到的介绍")
        expect(page.locator("#hint-产品故事")).to_be_visible()
        expect(page.locator('[data-field="产品故事"]')).to_have_attribute("aria-describedby","hint-产品故事")
        page.locator('[data-field="产品故事"]').fill("新顾客文案")
        expect(page.get_by_role("button",name="顾客菜单资料",exact=True)).to_have_text("顾客菜单资料 · 1项")
        page.locator("#upmPreviewButton").click()
        expect(page.locator("#upmPreviewResult")).to_contain_text("新顾客文案")
        assert not submitted
        page.get_by_role("button",name="员工制作资料",exact=True).click()
        page.locator('[data-field="配方文字"]').fill("测试混合修改")
        page.locator("#submitEdit").click()
        expect(page.locator("#fieldFeedback")).to_contain_text("请先分开提交")
        expect(page.locator("#fieldFeedback")).to_contain_text("产品故事")
        expect(page.locator("#fieldFeedback")).to_contain_text("配方文字")
        expect(page.get_by_role("button",name="员工制作资料",exact=True)).to_have_text("员工制作资料 · 1项")
        assert not submitted
        page.get_by_role("button",name="顾客菜单资料",exact=True).click()
        page.locator('[data-field="产品故事"]').fill("原故事")
        page.get_by_role("button",name="员工制作资料",exact=True).click()
        page.locator('[data-field="配方文字"]').fill("")
        page.locator("#reasonPanel").evaluate("(el)=>el.open=true")
        page.locator("#reason").fill("本次测试修改制作标准")
        page.locator("#submitEdit").click()
        expect(page.locator('[data-field="配方文字"]')).to_have_attribute("aria-invalid","true")
        expect(page.locator("#fieldFeedback")).to_contain_text("不能清空")
        assert not submitted
        page.locator('[data-field="配方文字"]').fill("更新标准")
        page.locator("#submitEdit").click()
        page.locator("#editReviewConfirm").click()
        expect(page.locator("#recoveryTitle")).to_have_text("需要确认本次提交结果")
        assert len(submitted)==1
        page.get_by_role("button",name="核对并继续").click()
        expect(page.locator("#notice")).to_contain_text("test-draft-1")
        expect(page.locator("#workspaceReceipt")).to_contain_text("test-draft-1")
        expect(page.locator("#editTitle")).to_be_visible()
        assert len(submitted)==1
        assert submitted[-1]["fields"]=={"配方文字":"更新标准"}
        page.get_by_role("button",name="商品与套餐",exact=True).click()
        if page.locator("#backList").is_visible():
            page.locator("#backList").click()
        expect(page.locator("#domain")).to_be_visible()
        page.locator("#domain").select_option("Q")
        expect(page.locator("#records")).to_contain_text("测试报价")
        page.locator("#records button").click()
        # Choose a real T-row store code rather than its permanent T record ID.
        page.get_by_role("button",name="销售与供应",exact=True).click()
        ref=page.locator(".catalog-ref").filter(has=page.locator('select option[value="T"]'))
        ref.get_by_role("button",name="查找").click()
        ref.get_by_role("button",name="测试店",exact=True).click()
        expect(page.locator('[data-field="门店ID"]')).to_have_value("BSVT")
        page.locator("#reasonPanel").evaluate("(el)=>el.open=true")
        page.locator("#reason").fill("本次测试调整门店报价")
        page.locator("#submitEdit").click()
        page.locator("#editReviewConfirm").click()
        expect(page.locator("#notice")).to_contain_text("test-draft-2")
        assert submitted[-1]["fields"]=={"门店ID":"BSVT"}
        sale_available=True
        page.get_by_role("button",name="上下架",exact=True).click()
        page.locator("#saleRefresh").click()
        expect(page.locator("#saleRows")).to_contain_text("测试成品")
        expect(page.locator("#saleRows")).to_contain_text("原核准名称")
        expect(page.locator("#saleRows")).to_contain_text("¥88.00")
        page.locator("#saleRows").get_by_role("button",name="重新核准",exact=True).click()
        expect(page.locator("#saleSelection")).to_contain_text("重新核准 · 测试成品")
        page.locator("#saleReason").fill("本次测试申请商品上架")
        page.locator("#saleSubmit").click()
        expect(page.locator("#notice")).to_contain_text("test-draft-3")
        assert submitted[-1]["fields"]=={"C000001":"LIST"}
        assert submitted[-1]["baseline_sha256"]==SHA
        page.get_by_role("button",name="商品与套餐",exact=True).click()
        if page.locator("#backList").is_visible():
            page.locator("#backList").click()
        expect(page.locator("#domain")).to_be_visible()
        page.locator("#domain").select_option("C")
        expect(page.locator("#records")).to_contain_text("测试成品")
        page.locator("#newBtn").click()
        expect(page.locator("#autoIdNote")).to_be_visible()
        expect(page.locator("#record")).not_to_be_visible()
        expect(page.locator(".catalog-list")).not_to_be_visible()
        page.locator('[data-field="商品名称"]').fill("测试新增商品")
        page.locator("#submitEdit").click()
        page.locator("#editReviewConfirm").click()
        expect(page.locator("#notice")).to_contain_text("系统分配永久编号：C000002")
        assert submitted[-1]["kind"]=="create" and submitted[-1]["record_id"]==""
        assert submitted[-1]["fields"]=={"商品名称":"测试新增商品"}
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth+2")
        page.goto("https://bsv-ux.test/hq/catalog?product=C000001")
        expect(page.locator("#productWorkspaceTitle")).to_contain_text("测试成品")
        expect(page.locator("#productWorkspaceId")).to_contain_text("C000001")
        assert not errors
        browser.close()
