#!/usr/bin/env python3
"""Browser regression tests using only synthetic text; no copyrighted book content."""
import functools, json, shutil, subprocess, sys, tempfile, threading, zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
def fb2(path, label, encoding="utf-8"):
    text = '<?xml version="1.0" encoding="'+encoding+'"?>'
    text += '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><body><section><title><p>'+label+'</p></title>'
    text += '<p>Тестовый абзац для проверки интерфейса.</p>'*160
    text += '</section></body></FictionBook>'
    path.write_bytes(text.encode(encoding))

def epub(path):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype","application/epub+zip",compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
        z.writestr("OPS/book.opf",'<package xmlns="http://www.idpf.org/2007/opf"><manifest><item id="c" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c"/></spine></package>')
        z.writestr("OPS/chapter.xhtml",'<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Проверка EPUB</h1><p>Синтетический текст.</p></body></html>')

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_): pass

def main():
    catalog=json.loads((ROOT/"data/catalog.json").read_text(encoding="utf-8"))
    files=[(b,f) for b in catalog for f in b.get("telegramFiles",[])]
    ids=[f["url"].rsplit("/",1)[1] for _,f in files]
    assert len(set(ids))==len(ids) and {"135","136"} <= set(ids)
    epub_book,epub_file=next((b,f) for b,f in files if ".epub" in f["title"].lower())
    eid=int(epub_file["url"].rsplit("/",1)[1])
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp); site=base/"site"; site.mkdir()
        for filename in ["index.html","styles.css","app.js","edition-reader.js"]:
            shutil.copyfile(ROOT/filename,site/filename)
        (site/"data/editions").mkdir(parents=True)
        shutil.copyfile(ROOT/"data/catalog.json",site/"data/catalog.json")
        (site/"data/editions/index.json").write_text("{}",encoding="utf-8")
        exp=base/"export"; exp.mkdir()
        fb2(exp/"135.fb2","Проверка FB2")
        fb2(exp/"136.fb2","Локальное издание","windows-1251")
        epub(exp/"sample.epub")
        (exp/"result.json").write_text(json.dumps({"id":2216286519,"messages":[{"id":135,"file":"135.fb2"},{"id":eid,"file":"sample.epub"}]}),encoding="utf-8")
        cmd=[sys.executable,str(ROOT/"tools/import_editions.py"),str(exp/"result.json"),"--repo",str(site)]
        dry=subprocess.run(cmd,capture_output=True,text=True,check=True)
        assert "validated: 2" in dry.stdout and not (site/"data/editions/135.fb2").exists()
        subprocess.run(cmd+["--apply","--allow-partial","--rights-note","Synthetic test fixture only"],capture_output=True,check=True)
        idx=json.loads((site/"data/editions/index.json").read_text())
        assert set(idx)=={"135",str(eid)}
        print("PASS: exact-ID import, dry run and partial import gate",flush=True)
        server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(site)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{server.server_port}/"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":360,"height":780},accept_downloads=True)
                page.route("https://telegram.org/**",lambda r:r.fulfill(status=200,content_type="application/javascript",body=""))
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(url);page.locator("#catalog .book-card").first.wait_for()
                page.locator("#search").fill("Таинственный противник")
                card=page.locator(".book-card").filter(has_text="Таинственный противник")
                card.get_by_role("button",name="Читать",exact=True).click()
                rows=page.locator(".edition-row")
                assert rows.count()==2
                first=rows.filter(has_text="2008");second=rows.filter(has_text="2015")
                first.get_by_role("button",name="Читать",exact=True).click()
                page.locator(".reading-body").wait_for()
                assert "Проверка FB2" in page.locator(".reading-body").inner_text()
                assert page.locator("#reader-controls").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                before=page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--reader-size')")
                page.locator("#font-plus").click()
                assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--reader-size')")!=before
                page.evaluate("window.scrollTo({top:1800,behavior:'instant'})")
                page.wait_for_timeout(500)
                assert page.evaluate("Number(localStorage.getItem('christie-reader-v1:position:edition:135'))")>0
                page.locator("#reader-back").click()
                page.locator(".book-card").filter(has_text="Таинственный противник").get_by_role("button",name="Читать",exact=True).click()
                first=page.locator(".edition-row").filter(has_text="2008")
                first.get_by_role("button",name="Читать",exact=True).click()
                page.locator(".reading-body").wait_for()
                page.wait_for_timeout(350)
                assert page.evaluate("scrollY")>1200
                with page.expect_download() as dl:
                    first.get_by_role("button",name="Скачать FB2",exact=True).click()
                assert dl.value.suggested_filename.endswith(".fb2")
                second=page.locator(".edition-row").filter(has_text="2015")
                with page.expect_file_chooser() as picker:
                    second.get_by_role("button",name="Читать файл",exact=True).click()
                picker.value.set_files(exp/"136.fb2")
                page.wait_for_function("document.querySelector('.reading-body')?.textContent.includes('Локальное издание')")
                assert page.locator(".reading-title").inner_text()=="136.fb2"
                print("PASS: FB2, Windows-1251, edition selection, download, reading position, mobile, font controls",flush=True)
                page.goto(url+"?book="+str(epub_book["id"]))
                target=page.locator(".edition-row").filter(has_text=epub_file["title"].replace(".epub","").split("· №")[0].strip())
                # The exact published filename is visible; choose the connected EPUB row.
                target=page.locator(".edition-row").filter(has=page.get_by_role("button",name="Скачать EPUB",exact=True))
                target.get_by_role("button",name="Читать",exact=True).click()
                page.wait_for_function("document.querySelector('.reading-body')?.textContent.includes('Проверка EPUB')")
                page.locator("#theme").click()
                assert page.evaluate("document.documentElement.dataset.theme")=="dark"
                rejected=page.evaluate("""() => {try {EditionReader.fromFB2(new TextEncoder().encode('<!DOCTYPE x [<!ENTITY z "test">]><FictionBook/>').buffer);return false;}catch{return true;}}""")
                assert rejected
                assert not errors,errors
                print("PASS: EPUB ZIP/spine, dark theme, malformed XML rejection; no JS exceptions",flush=True)
                browser.close()
        finally:server.shutdown()
if __name__=="__main__":main()
