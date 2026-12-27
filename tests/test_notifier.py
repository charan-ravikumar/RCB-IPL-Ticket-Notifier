"""The decisions of the watch loop, with a scripted page instead of a browser and a list instead of Twilio."""

import pytest

import rcb_ticket_notifier as n

LIVE = "Royal Challengers Bengaluru vs Chennai Super Kings, Sun, Apr 5"
CLOSED = "TICKETS NOT AVAILABLE. Please await further announcements."
OPEN_WITH_BUTTON = LIVE + " BUY TICKETS"
BROKEN = "502 Bad Gateway"


class FakeDriver:
    """Shows the scripted pages one after the other; the last one repeats. An exception instance is a page that fails to load."""

    def __init__(self, pages):
        self.pages = list(pages)

    def refresh(self):
        self.current = self.pages.pop(0) if len(self.pages) > 1 else self.pages[0]
        if isinstance(self.current, Exception):
            raise self.current

    def find_element(self, *_):
        return type("Body", (), {"text": self.current})()

    def get(self, _url):
        pass

    def quit(self):
        pass


@pytest.fixture
def run(monkeypatch):
    """Runs ``main`` over scripted pages and returns the SMS texts it sent."""

    def _run(*pages, max_sleeps=200):
        driver, sent, sleeps = FakeDriver(pages), [], []

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) > max_sleeps:
                raise AssertionError("the loop did not stop")

        monkeypatch.setattr(n, "TRIGGER_TEXTS", ["CHENNAI SUPER KINGS"])
        monkeypatch.setattr(n, "HEALTH_CHECKS", ["BUY TICKETS", "TICKETS NOT AVAILABLE"])
        monkeypatch.setattr(n, "RECIPIENTS", [])
        monkeypatch.setattr(n, "load_recipients", lambda: [{"name": "test"}])
        monkeypatch.setattr(n, "make_driver", lambda: driver)
        monkeypatch.setattr(n, "WebDriverWait", lambda *_: type("W", (), {"until": lambda self, _c: None})())
        monkeypatch.setattr(n, "notify", lambda sms_body, wa_text: sent.append(sms_body))
        monkeypatch.setattr(n.time, "sleep", sleep)
        n.main()
        return sent

    return _run


def live_alerts(sent):
    return [s for s in sent if "TICKETS LIVE" in s]


def down_alerts(sent):
    return [s for s in sent if "DOWN" in s]


def test_tickets_going_live_sends_the_burst_and_stops(run):
    sent = run(CLOSED, CLOSED, OPEN_WITH_BUTTON)
    assert len(live_alerts(sent)) == n.NUM_ALERTS and not down_alerts(sent)


def test_tickets_live_on_a_page_without_the_health_text_is_not_reported_as_an_outage(run):
    """Regression: the health check ran first, so a redesigned page with tickets on sale sent "site is DOWN" instead."""
    sent = run(CLOSED, LIVE)
    assert len(live_alerts(sent)) == n.NUM_ALERTS and not down_alerts(sent)


def test_tickets_appearing_during_an_outage_burst_end_it_at_once(run):
    sent = run(CLOSED, BROKEN, LIVE)
    assert len(down_alerts(sent)) == 1 and len(live_alerts(sent)) == n.NUM_ALERTS


def test_an_outage_that_recovers_is_reported_and_watching_goes_on(run):
    sent = run(CLOSED, RuntimeError("timeout"), CLOSED, CLOSED, OPEN_WITH_BUTTON)
    assert len(down_alerts(sent)) == 1 and any("BACK UP" in s for s in sent) and len(live_alerts(sent)) == n.NUM_ALERTS


def test_matching_ignores_case():
    assert n.first_match(["Chennai Super Kings"], "RCB VS CHENNAI SUPER KINGS") == "Chennai Super Kings"
    assert n.first_match(["Mumbai"], "RCB VS CHENNAI SUPER KINGS") is None


def test_an_incomplete_recipient_stops_the_start(monkeypatch):
    monkeypatch.setenv("RECIPIENT_1_PHONE", "+910000000000")
    monkeypatch.delenv("RECIPIENT_1_ACCOUNT_SID", raising=False)
    with pytest.raises(SystemExit, match="RECIPIENT_1 needs"):
        n.load_recipients()
