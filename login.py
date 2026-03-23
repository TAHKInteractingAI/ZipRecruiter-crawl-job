from playwright.sync_api import sync_playwright

from ZipRecruiterCrawler import JOB, LOCATION

AUTH_FILE = "zip_auth.json"

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        channel="chrome"
    )

    context = browser.new_context()
    page = context.new_page()

    print("🔐 Please log in to ZipRecruiter manually.")
    page.goto("https://www.ziprecruiter.com/jobs-search?"
    f"search={JOB}&location={LOCATION}")

    print("👉 After login, press ENTER here.")
    input()

    context.storage_state(path=AUTH_FILE)
    print(f"✅ Login session saved to {AUTH_FILE}")

    browser.close()
