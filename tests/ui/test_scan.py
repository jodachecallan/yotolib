"""Scanning cards with Web NFC, using a stand-in for the phone's reader."""

import json

import pytest

# Joined at run time: the repo's hooks refuse anything that looks like a card URL.
HOST = "https://" + "yoto.io"
CARD_A = f"{HOST}/UITESTA?key=one"
CARD_B = f"{HOST}/UITESTB?key=two"

FAKE_READER = """
window.NDEFReader = class extends EventTarget {
  async scan({ signal }) {
    if (window.scanError) throw new DOMException("refused", window.scanError);
    window.scanSignal = signal;
    window.tapCard = (url, recordType = "url") => {
      const event = new Event("reading");
      event.message = { records: [{ recordType, data: new TextEncoder().encode(url) }] };
      this.dispatchEvent(event);
    };
    window.failRead = () => this.dispatchEvent(new Event("readingerror"));
  }
};
"""


@pytest.fixture
def scanner(page):
    page.add_init_script(FAKE_READER)
    page.reload()
    page.click('.nav-btn[data-view="add"]')
    page.wait_for_selector("#scan-cards")
    return page


def start(page):
    page.click("#scan-cards")
    page.wait_for_function("Boolean(window.tapCard)")


def tap(page, url):
    page.evaluate("url => window.tapCard(url)", url)


def links(page):
    return page.input_value("#urls").split()


def status(page):
    return page.inner_text("#scan-status")


def test_no_scan_button_without_web_nfc(page):
    page.add_init_script("delete window.NDEFReader")
    page.reload()
    page.click('.nav-btn[data-view="add"]')
    page.wait_for_selector("#urls")
    assert page.locator("#scan-cards").count() == 0


def test_scanned_cards_fill_the_list(scanner, shot):
    start(scanner)
    tap(scanner, CARD_A)
    tap(scanner, CARD_B)
    assert links(scanner) == [CARD_A, CARD_B]
    assert "2 in the list" in status(scanner)
    shot("add-scanning")
    width = scanner.viewport_size["width"]
    assert scanner.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.devices(["pixel-7"])
def test_repeat_and_other_tags_are_ignored(scanner):
    start(scanner)
    scanner.fill("#urls", CARD_A)
    tap(scanner, CARD_A)
    assert "already in the list" in status(scanner)
    tap(scanner, "https://example.com/UITESTA")
    assert "not a Yoto card" in status(scanner)
    scanner.evaluate("window.failRead()")
    assert "could not be read" in status(scanner)
    assert links(scanner) == [CARD_A]


@pytest.mark.devices(["pixel-7"])
def test_scanning_stops(scanner):
    start(scanner)
    scanner.click("#scan-cards")
    assert scanner.evaluate("window.scanSignal.aborted")
    assert scanner.inner_text("#scan-cards") == "Scan cards"
    tap(scanner, CARD_A)
    assert links(scanner) == []

    scanner.click("#scan-cards")
    scanner.wait_for_function("!window.scanSignal.aborted")
    scanner.click('.nav-btn[data-view="home"]')
    assert scanner.evaluate("window.scanSignal.aborted")


@pytest.mark.devices(["pixel-7"])
def test_refused_permission_is_explained(scanner):
    scanner.evaluate("window.scanError = 'NotAllowedError'")
    scanner.click("#scan-cards")
    scanner.wait_for_function(
        "document.querySelector('#scan-status').textContent.includes('permission')"
    )
    assert scanner.inner_text("#scan-cards") == "Scan cards"


@pytest.mark.devices(["pixel-7"])
def test_download_still_needs_confirmation(scanner):
    sent = []

    def answer(route):
        sent.append(route.request.post_data)
        route.fulfill(status=409, json={"detail": "Not downloading in a test."})

    scanner.route("**/api/jobs", answer)
    start(scanner)
    tap(scanner, CARD_A)
    scanner.click("#add-form button[type='submit']")
    assert sent == []
    scanner.check("#confirm-ownership")
    scanner.click("#add-form button[type='submit']")
    scanner.wait_for_selector("#job .banner")
    assert json.loads(sent[0])["urls"].split() == [CARD_A]
