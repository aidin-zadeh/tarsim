"""Exercise the local P01 conversation and exact-artifact exports in Chromium."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        base = "http://127.0.0.1:5173"
        page.goto(base, wait_until="networkidle")
        fixtures = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "p01"
        page.get_by_label("Message the Figure Designer").fill(
            "Show broad pretraining leading to one shared checkpoint and three adaptation routes. "
            "Use the reference for composition and the passage for evidence."
        )
        page.get_by_label("Add attachments").click()
        reference = browser.new_page(viewport={"width": 540, "height": 522})
        reference.goto((fixtures / "p01-foundation-model-tarsim.svg").as_uri())
        preview = reference.screenshot()
        reference.close()
        page.get_by_label("Add files").set_input_files([{
            "name": "p01-source.md", "mimeType": "text/markdown",
            "buffer": (fixtures / "p01-source.md").read_bytes(),
        }, {
            "name": "editorial-reference.png", "mimeType": "image/png", "buffer": preview,
        }])
        page.get_by_role("button", name="Send", exact=True).click()
        expect(page.get_by_role("button", name="Menu", exact=True)).to_be_disabled()
        more = page.get_by_role("button", name="Show more", exact=True)
        if more.is_visible():
            group = more.locator("xpath=..")
            expect(group.locator(".project-link")).to_have_count(4)
            more.click()
            assert page.locator(".chat-list.expanded").evaluate("list => list.children.length > 4")
            page.get_by_role("button", name="Show less", exact=True).click()
            expect(group.locator(".project-link")).to_have_count(4)

        def send(text: str) -> None:
            page.get_by_role("textbox", name="Message the Figure Designer").fill(text)
            page.get_by_role("button", name="Send", exact=True).click()

        page.get_by_role("button", name="Confirm brief", exact=True).click()
        expect(page.get_by_alt_text("Proposed visual concept")).to_be_visible()
        page.get_by_role("button", name="Adopt concept", exact=True).click()
        canvas = page.get_by_role("complementary", name="Figure canvas")
        web = page.get_by_role("region", name="web article inline preview")
        expect(web).to_be_visible()
        assert web.locator("img").evaluate("image => Boolean(image.closest('.canvas-dock'))")
        page.get_by_role("button", name="Close canvas").click()
        expect(canvas).to_have_count(0)
        page.get_by_role("button", name="Open web article figure").click()
        expect(web).to_be_visible()
        web.get_by_role("button", name="Inspect evidence").click()
        web.locator(".canvas-connection").first.click(force=True)
        send("Show evidence")
        expect(page.get_by_text("lines", exact=False).last).to_be_visible()

        project_link = page.locator(".project-link[aria-current=page]")
        project_id = project_link.get_attribute("data-project-id")
        endpoint = f"{base}/api/v1/projects/{project_id}"
        page.reload(wait_until="networkidle")
        page.locator(f'.project-link[data-project-id="{project_id}"]').click()
        web.get_by_role("button", name="Review SVG").click()
        expect(web.locator("img")).to_be_visible()
        assert web.locator("img").evaluate("img => img.decode().then(() => img.naturalWidth)") == 360
        web.get_by_role("button", name="Approve this preview and export").click()
        expect(web.get_by_text("Approved", exact=True)).to_be_visible()
        web_approval = page.request.get(endpoint).json()["approvals"]["web-article-inline"]

        send("Move Task context first in the newsletter")
        newsletter = page.get_by_role("region", name="newsletter body preview")
        expect(newsletter).to_be_visible()
        assert newsletter.locator("img").evaluate("img => img.decode().then(() => img.naturalWidth)") == 1200
        expect(newsletter.get_by_role("button", name="Approve this preview and export")).to_be_visible()
        page.screenshot(path=str(Path("/tmp/tarsim-p01-canvas.png")))
        newsletter.screenshot(path=str(Path("/tmp/tarsim-p01-editorial.png")))
        newsletter.get_by_role("button", name="Approve this preview and export").click()
        expect(page.get_by_text("Both placements are approved.", exact=False)).to_be_visible()

        project = page.request.get(endpoint).json()
        assert project["approvals"]["web-article-inline"] == web_approval
        assert project["variants"]["newsletter-body"]["scene"]["objects"][2]["element_id"] == "task-context"
        assert project["variants"]["web-article-inline"]["scene"]["objects"][2]["element_id"] == "frozen-features"
        assert len(project["exports"]) == 3
        for artifact in project["exports"]:
            variant = project["variants"][artifact["placement"]]
            preview_path = variant[f"preview_{artifact['format']}_path"]
            assert page.request.get(f"{endpoint}/assets/{artifact['path']}").body() == page.request.get(
                f"{endpoint}/assets/{preview_path}"
            ).body()
        browser.close()
    print("/tmp/tarsim-p01-editorial.png")


if __name__ == "__main__":
    main()
