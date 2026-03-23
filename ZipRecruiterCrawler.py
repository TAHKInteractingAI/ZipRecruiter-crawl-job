from playwright.sync_api import sync_playwright
import os
import csv
import re
import argparse
import time
from requests import options

FILTER_OPTIONS = {
    "Apply type": {
        "type": "radio",
        "options": [
            "All apply types",
            "Quick apply only"
        ]
    },
    "Remote options": {
        "type": "radio",
        "options": [
            "All remote/on-site",
            "On-site",
            "Hybrid",
            "Remote"
        ]
    },
    "Distance": {
        "type": "distance",
        "options": [
            "5mi",
            "10mi",
            "25mi",
            "50mi",
            "100mi+"
        ]
    },
    "Date posted": {
        "type": "radio",
        "options": [
            "Posted anytime",
            "Within 30 days",
            "Within 10 days",
            "Within 5 days",
            "Within 1 day"
        ]
    },
    "Employment types": {
        "type": "radio",
        "options": [
            "All employment types",
            "Full Time",
            "Part Time",
            "Contract",
            "Temporary",
            "Per Diem",
            "Other"
        ]
    },
    "Experience level": {
        "type": "checkbox-remove",
        "options": [
            "No experience needed",
            "Junior level",
            "Mid level",
            "Senior level and above"
        ]
    }
}


import sys
import os

def get_app_dir():
    # If running as a PyInstaller EXE
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)

    # If running as normal .py
    return os.path.dirname(os.path.abspath(__file__))


def get_unique_output_path(base_path):
    if not os.path.exists(base_path):
        return base_path

    name, ext = os.path.splitext(base_path)
    counter = 2

    while True:
        new_path = f"{name}_{counter}{ext}"
        if not os.path.exists(new_path):
            return new_path
        counter += 1


def prompt_text_only(message):
    while True:
        value = input(message).strip()
        if not value:
            print("[WARN] This field is required.")
            continue

        if not re.fullmatch(r"[A-Za-z ]+", value):
            print("[WARN] Please use letters and spaces only.")
            continue

        return value


def prompt_number_only(message):
    while True:
        value = input(message).strip()
        if not value:
            print("[WARN] This field is required.")
            continue

        if not value.isdigit() or int(value) <= 0:
            print("[WARN] Please enter a positive number.")
            continue

        return int(value)


job_title = prompt_text_only("Enter job title: ")
location = prompt_text_only("Enter location: ")
max_pages = prompt_number_only("How many pages to crawl? ")


JOB = job_title
LOCATION = location
MAX_PAGES = max_pages

APP_DIR = get_app_dir()
safe_title = JOB.lower().replace(" ", "_")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_OUTPUT = os.path.join(APP_DIR, f"{safe_title}_jobs.csv")
OUTPUT_FILE = get_unique_output_path(BASE_OUTPUT)


AUTH_FILE = "zip_auth.json"
if not os.path.exists(AUTH_FILE):
    print("❌ No login session found.")
    print("👉 Run zip_login.py first.")
    exit(1)

jobs = []


def build_url(page):
    return (
        "https://www.ziprecruiter.com/jobs-search?"
        f"search={JOB}&location={LOCATION}&page={page}"
    )


def wait(seconds):
    time.sleep(seconds/1000)


def scroll_dialog_to_bottom(dialog, pause=500, max_rounds=15):
    last_height = 0

    for i in range(max_rounds):
        current_height = dialog.evaluate("el => el.scrollHeight")
        if current_height == last_height:
            break  # no more content

        dialog.evaluate("el => el.scrollTop = el.scrollHeight")
        page.wait_for_timeout(pause)
        last_height = current_height


def scroll_dialog_until_visible(dialog, target, max_rounds=10):
    for _ in range(max_rounds):
        if target.is_visible():
            return True

        dialog.evaluate("el => el.scrollTop += 300")
        page.wait_for_timeout(300)

    return False


def apply_be_seen_first(filter_dialog, enable: bool):
    if not enable:
        print("[INFO] Be Seen First not enabled (default)")
        return

    heading = filter_dialog.get_by_role(
        "heading",
        name="Be Seen First",
        level=4
    )

    if heading.count() == 0:
        print("[WARN] Be Seen First heading not found")
        return

    block = heading.locator("xpath=ancestor::div[1]")

    # 🔑 Find the option text, then its label
    option_text = block.locator("span", has_text="Be Seen First")
    if option_text.count() == 0:
        print("[WARN] Be Seen First option text not found")
        return

    label = option_text.locator("xpath=ancestor::label")
    if label.count() == 0:
        print("[WARN] Be Seen First label not found")
        return

    label.scroll_into_view_if_needed()
    label.click()
    print("[+] Enabled Be Seen First")


def select_radio_filter(filter_dialog, filter_name, option_text):
    print(f"[INFO] Applying filter: {filter_name} → {option_text}")

    # 1️⃣ Find filter heading by exact text
    heading = filter_dialog.get_by_role(
        "heading",
        name=filter_name,
        level=4
    )

    if heading.count() == 0:
        print(f"[WARN] Filter '{filter_name}' not found")
        return False

    # 2️⃣ Scroll filter into view
    heading.scroll_into_view_if_needed()
    page.wait_for_timeout(300)

    # 3️⃣ Get the radiogroup immediately following the heading
    radiogroup = heading.locator(
    "xpath=ancestor::div[1]//div[@role='radiogroup']"
    )   

    if radiogroup.count() == 0:
        print(f"[WARN] Radiogroup not found for '{filter_name}'")
        return False

    # 4️⃣ Find option by EXACT text match
    option_p = radiogroup.locator(
        "p",
        has_text=re.compile(rf"^{re.escape(option_text)}$", re.I)
    )

    if option_p.count() == 0:
        print(f"[WARN] Option '{option_text}' not found in '{filter_name}'")
        return False

    # 5️⃣ Click the label (real clickable target)
    label = option_p.first.locator("xpath=ancestor::label[1]")
    label.scroll_into_view_if_needed()
    page.wait_for_timeout(2000)
    label.click()

    print(f"[OK] Applied '{filter_name}': {option_text}")
    return True


def apply_salary_range(filter_dialog, min_salary: str | None, max_salary: str | None):
    if not min_salary and not max_salary:
        print("[INFO] Salary range skipped")
        return

    heading = filter_dialog.get_by_role(
        "heading",
        name="Salary range",
        level=4
    )

    if heading.count() == 0:
        print("[WARN] Salary range heading not found")
        return

    block = heading.locator("xpath=ancestor::div[1]")

    def fill_salary(label_name: str, value: str):
        label = block.get_by_text(label_name, exact=True)
        if label.count() == 0:
            print(f"[WARN] Salary label '{label_name}' not found")
            return

        container = label.locator("xpath=ancestor::div[1]")
        textbox = container.get_by_role("textbox")

        if textbox.count() == 0:
            print(f"[WARN] Salary textbox for '{label_name}' not found")
            return

        textbox.scroll_into_view_if_needed()
        textbox.click()
        textbox.fill("")            # safe clear
        textbox.type(value, delay=50)

        print(f"[+] Set {label_name} salary: ${value}")

    # ✅ Minimum is always safe to set
    if min_salary:
        fill_salary("Minimum", min_salary)

    # ✅ Maximum ONLY if user explicitly sets it
    if max_salary:
        fill_salary("Maximum", max_salary)
    else:
        print("[INFO] Keeping default maximum salary ($300,000)")


def apply_distance_filter(filter_dialog, distance_text: str | None):
    if not distance_text:
        print("[INFO] Distance filter skipped")
        return
        
    label_text = filter_dialog.get_by_text("Distance", exact=True)

    if label_text.count() == 0:
        print("[WARN] Distance label not found")
        return

    # go up to the distance block
    block = label_text.locator("xpath=ancestor::div[2]")

    fieldset = block.locator("fieldset")
    if fieldset.count() == 0:
        print("[WARN] Distance fieldset not found")
        return

    options = fieldset.locator("p")
    if options.count() == 0:
        print("[WARN] No distance options found")
        return

    for i in range(options.count()):
        p = options.nth(i)
        text = p.inner_text().strip()

        if text == distance_text:
            radio = p.locator('xpath=preceding-sibling::div[@role="radio"]')
            if radio.count() == 0:
                print(f"[WARN] Radio button for '{distance_text}' not found")
                return
            checked = radio.get_attribute("aria-checked") == "true"
            if checked:
                print(f"[INFO] Distance '{distance_text}' already selected")
                return
            else:
                radio.scroll_into_view_if_needed()
                radio.click(force=True)
            print(f"[+] Selected distance: {text}")
            return

    print(f"[WARN] Distance option '{distance_text}' not found")


def apply_experience_level_removal(filter_dialog, remove_levels):
    if not remove_levels:
        print("[INFO] Keeping all experience levels")
        return

    heading = filter_dialog.get_by_role(
        "heading",
        name="Experience level",
        level=4
    )

    if heading.count() == 0:
        print("[WARN] Experience level heading not found")
        return

    block = heading.locator("xpath=ancestor::div[1]")
    group = block.locator('div[role="group"]')
    fieldset = group.locator("fieldset")

    if fieldset.count() == 0:
        print("[WARN] Experience level group not found")
        return

    options = fieldset.locator("p")

    for i in range(options.count()):
        p = options.nth(i)
        option_name = p.inner_text().strip()

        if option_name in remove_levels:
            # 🔑 CLICK THE LABEL, NOT THE CHECKBOX
            label = p.locator("xpath=ancestor::label")

            if label.count() == 0:
                continue

            label.scroll_into_view_if_needed()
            label.click()
            print(f"[-] Removed experience level: {option_name}")


def prompt_user_for_experience_removal(options):
    print("\n📌 Experience level (all selected by default)")
    print("Choose up to 3 options to REMOVE")
    print("(Press Enter to keep all)")

    for idx, opt in enumerate(options, 1):
        print(f"{idx}. {opt}")

    raw = input("Enter numbers to remove (comma-separated): ").strip()

    if not raw:
        return []  # remove nothing

    try:
        indexes = [int(i.strip()) for i in raw.split(",")]
    except ValueError:
        print("[WARN] Invalid input, keeping all experience levels")
        return []

    to_remove = []
    for i in indexes:
        if 1 <= i <= len(options):
            to_remove.append(options[i - 1])

    if len(to_remove) >= len(options):
        print("[WARN] Cannot remove all experience levels, keeping all")
        return []

    return to_remove


def prompt_user_for_filter(filter_name, filter_config):
    options = filter_config["options"]
    filter_type = filter_config["type"]

    print(f"\n📌 {filter_name}")
    print("-" * (len(filter_name) + 4))

    for idx, opt in enumerate(options, 1):
        print(f"{idx}. {opt}")

    if filter_type == "radio":
        prompt = "Choose ONE option number (Enter to skip): "
    else:
        prompt = "Choose option number (Enter to skip): "

    raw = input(prompt).strip()

    if not raw:
        return None  # user skipped

    try:
        indexes = [int(i.strip()) for i in raw.split(",")]
    except ValueError:
        print("[WARN] Invalid input, skipping this filter")
        return None

    chosen = []
    for i in indexes:
        if 1 <= i <= len(options):
            chosen.append(options[i - 1])

    if not chosen:
        print("[WARN] No valid options selected, skipping")
        return None

    return chosen


def scroll_until_pagination(page, max_rounds=15):
    for _ in range(max_rounds):
        buttons = page.get_by_role("button", name=re.compile(r"^\d+$"))
        if buttons.count() > 0:
            return True

        page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
        page.wait_for_timeout(800)

    return False


def go_to_page_number(page, page_number: int):
    print(f"[INFO] Navigating to page {page_number}")

    found = scroll_until_pagination(page)
    if not found:
        print("[WARN] Pagination not found")
        return False

    page_button = page.get_by_role(
        "button",
        name=str(page_number)
    )

    if page_button.count() == 0:
        print(f"[WARN] Page button {page_number} not found")
        return False

    page_button.first.scroll_into_view_if_needed()
    page_button.first.click(force=True)

    # Wait for results refresh
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)

    print(f"[✓] Moved to page {page_number}")
    return True


def click_apply_filters(filter_dialog):
    footer = filter_dialog.locator('[data-testid="footer"]')

    if footer.count() == 0:
        print("[WARN] Filter footer not found")
        return False

    button = footer.get_by_role("button", name="Apply Filters")

    if button.count() == 0:
        print("[WARN] Apply Filters button not found")
        return False

    button.scroll_into_view_if_needed()

    try:
        button.wait_for(state="visible", timeout=5000)
        button.click(force=True)  # 🔑 key line
        print("[✓] Filters applied")
        return True
    except Exception as e:
        print(f"[WARN] Failed to click Apply Filters: {e}")
        return False


with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        channel="chrome"
    )

    context = browser.new_context(
        storage_state=AUTH_FILE
    )
    page = context.new_page()

    USER_FILTER_CHOICES = {}

    # ===== PROMPT USER FOR FILTERS =====
    raw = input('Enable "Be Seen First"? (y/n, Enter = no): ').strip().lower()
    ENABLE_BE_SEEN_FIRST = raw == "y"
    for filter_name, config in FILTER_OPTIONS.items():
        if filter_name == "Experience level":
            continue  # handled separately
        user_choice = prompt_user_for_filter(filter_name, config)
        if user_choice:
            USER_FILTER_CHOICES[filter_name] = user_choice
    min_salary = input("Minimum salary (Enter to skip): ").strip()
    max_salary = input("Maximum salary (Enter to skip, default = 300000$): ").strip()
    MIN_SALARY = min_salary if min_salary.isdigit() else None
    MAX_SALARY = max_salary if max_salary.isdigit() else None
    if MIN_SALARY is not None and MAX_SALARY is not None:
        if int(MAX_SALARY) < int(MIN_SALARY):
            print("[WARN] Maximum salary cannot be less than minimum, skipping all.")
            MAX_SALARY = None
            MIN_SALARY = None
    exp_options = FILTER_OPTIONS["Experience level"]["options"]
    REMOVE_EXPERIENCE = prompt_user_for_experience_removal(exp_options)

    page.goto(build_url(1))
    page.wait_for_load_state("networkidle")

    # ===== OPEN FILTER PANEL =====
    filter_button = (
        page.locator('[data-testid="filter-button-container"] button#zds-header-filters-button')
            .filter(has=page.locator(':visible'))
            .first
    )
    filter_button.wait_for(state="visible", timeout=10000)
    filter_button.click()
    wait(5000)  # Wait for panel animation
    filter_dialog = page.get_by_role("dialog").filter(has=page.locator(":visible"))
    filter_dialog.wait_for(state="visible", timeout=10000)

    # ===== APPLY FILTERS =====
    apply_be_seen_first(filter_dialog, ENABLE_BE_SEEN_FIRST)
    wait(2000)
    for filter_name, choice in USER_FILTER_CHOICES.items():
        ftype = FILTER_OPTIONS[filter_name]["type"]
        if ftype == "radio":
            select_radio_filter(filter_dialog, filter_name, choice[0])
        elif ftype == "distance":
            apply_distance_filter(filter_dialog, choice[0])
        wait(2000)
    apply_salary_range(filter_dialog, MIN_SALARY, MAX_SALARY)
    wait(2000)
    apply_experience_level_removal(filter_dialog, REMOVE_EXPERIENCE)
    wait(2000)
    scroll_dialog_to_bottom(filter_dialog)
    wait(2000)
    click_apply_filters(filter_dialog)
    page.wait_for_load_state("networkidle")
    wait(5000)  # Wait for results to load

    for page_num in range(1, MAX_PAGES + 1):
        print(f"[+] Crawling page {page_num}")
        
        if page_num > 1:
            success = go_to_page_number(page, page_num)
            if not success:
                print("[WARN] Stopping further page navigation.")
                break

        try:
            page.wait_for_selector('[id^="job-card-"]', timeout=15000)
        except:
            print("[WARN] No job cards found on this page, try again later or change filters.")
            break

        cards = page.locator('[id^="job-card-"]')
        count = cards.count()
        print(f"[DEBUG] Found {count} job cards")

        if count == 0:
            print("❌ No job cards found on this page, try again later or change filters.")
            break

        for i in range(count):
            card = cards.nth(i)

            # ----- TITLE  -----
            title_h2 = card.locator("h2")

            if title_h2.count() == 0:
                print("[WARN] No <h2> found for a job card, skipping.")
                continue

            title = title_h2.first.inner_text().strip()

            if not title:
                print("[WARN] Empty title found, skipping.")
                continue

            # ----- LINK -----
            link_locator = card.locator("a")
            link = link_locator.first.get_attribute("href")

            if link and link.startswith("/"):
                link = "https://www.ziprecruiter.com" + link
                
            # ----- COMPANY -----
            company_el = card.locator('[data-testid="job-card-company"]')
            company = (
                company_el.first.inner_text().strip()
                if company_el.count() > 0
                else "N/A"
            )

            # ----- LOCATION -----
            location_el = card.locator('[data-testid="job-card-location"]')
            location = (
                location_el.first.inner_text().strip()
                if location_el.count() > 0
                else "N/A"
            )

            # ----- SALARY -----
            salary = "N/A"

            p_tags = card.locator("p")
            for j in range(p_tags.count()):
                text = p_tags.nth(j).inner_text().strip()

                match = re.search(r"\$[0-9A-Za-z\s\-\+\/\$\.,]+", text)
                if match:
                    salary = match.group(0).strip()
                    break
            
            # ----- QUICK APPLY -----
            quick_apply = "No"
            qa = card.locator("p", has_text="Quick apply")
            if qa.count() > 0:
                quick_apply = "Yes"

            jobs.append({
                "title": title,
                "company": company,
                "location": location,
                "salary": salary,
                "quick_apply": quick_apply,
                "link": link,
            })

    browser.close()

# ===== EXPORT CSV =====
if jobs:
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["title", "company", "location", "salary", "quick_apply", "link"]
        )
        writer.writeheader()
        writer.writerows(jobs)

    print(f"\n✅ Exported {len(jobs)} jobs to {OUTPUT_FILE}")
else:
    print("\n⚠️ No jobs collected.")

print("\n🏁 Done, close in 10 second.")
time.sleep(10)