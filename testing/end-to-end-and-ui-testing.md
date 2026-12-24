---
title: End-to-end and UI testing
category: testing
tags: [e2e, ui-testing, browser-automation, playwright, cypress, selenium, page-object, visual-regression, component-testing, smoke-test]
use_cases:
  - "write browser tests for signup and checkout that do not break on every redesign"
  - "decide how many end-to-end tests to have and what they should cover"
  - "UI tests are slow and flaky in CI"
  - "run a smoke test against production after each deploy"
status: stable
last_verified: 2026-12-24
sources:
  - https://playwright.dev/docs/best-practices
  - https://playwright.dev/docs/auth
  - https://playwright.dev/docs/trace-viewer
  - https://testing-library.com/docs/queries/about/
  - https://martinfowler.com/bliki/PageObject.html
  - https://testing.googleblog.com/2015/04/just-say-no-to-more-end-to-end-tests.html
---

# End-to-end and UI testing

## Summary
An end-to-end (E2E) test drives the deployed system the way a user does, usually through a real browser, and checks an outcome the user cares about. It is the only test that proves the pieces work together, and also the slowest, most fragile and hardest to diagnose. Keep a small set covering the journeys that must never break, make them independent and free of sleeps, and push every other case down to cheaper tests.

## Key concepts
- **Critical user journey:** a path whose failure costs money or trust (sign up, log in, pay). E2E coverage is chosen by journey, not by code coverage.
- **User-facing locator:** find elements by role, label or text, as people and assistive technology do. Use a `data-testid` when there is no stable text. Avoid CSS paths and generated class names.
- **Auto-waiting and web-first assertions:** the tool retries until a condition holds or a deadline passes; `expect(locator).to_be_visible()` waits, while reading the state once and asserting on it does not.
- **Test isolation:** each test has a fresh browser context and its own data.
- **Page object:** a class that hides locators behind user actions, so a redesign changes one file.
- **Component test:** render one component in a browser with stubbed data; catches most UI logic bugs far faster than E2E.
- **Visual regression:** compare screenshots with an approved baseline.
- **Synthetic monitoring / smoke test:** one or two journeys run against production after a deploy or on a schedule.

## When to use / scenarios
- Journeys crossing frontend, backend, payment provider and email.
- A regression net before refactoring an untested app.
- Verifying browser behaviour that unit tests cannot see: redirects, cookies, CSP, file upload.
- When NOT: validation rules, permutations, error formatting or permissions matrices. Test those at unit, component or API level ([[testing-strategy-and-pyramid]]). Service compatibility is cheaper with contract tests ([[integration-and-contract-testing]]).

## How it works / example
Shape of a robust test (Playwright for Python; needs a running app and browsers):

```python fragment
import re
from playwright.sync_api import Page, expect

class CheckoutPage:
    def __init__(self, page: Page):
        self.page = page
    def pay_with(self, card: str):
        self.page.get_by_label("Card number").fill(card)
        self.page.get_by_role("button", name="Pay now").click()

def test_customer_can_buy(page: Page, api):              # `api` is your fixture: creates data over HTTP
    order = api.create_cart(items=["lamp"])              # set up through the API, not by clicking
    page.goto(f"/checkout/{order.id}")
    CheckoutPage(page).pay_with(TEST_CARD)
    expect(page).to_have_url(re.compile(r"/orders/\w+"))
    expect(page.get_by_role("heading", name="Thank you")).to_be_visible()
```

Why retrying assertions matter. The same check, once and with a deadline:

```python
import threading
import time

class Screen:
    """A page whose content arrives late, like any app that fetches data."""
    def __init__(self, delay):
        self.text = "Loading..."
        threading.Timer(delay, lambda: setattr(self, "text", "Thank you")).start()

def expect_text(screen, wanted, timeout=2.0, poll=0.01):
    deadline = time.monotonic() + timeout
    while screen.text != wanted:
        if time.monotonic() > deadline:
            raise AssertionError(f"expected {wanted!r}, still {screen.text!r} after {timeout}s")
        time.sleep(poll)

screen = Screen(delay=0.1)
assert screen.text != "Thank you"                 # check once: a race, fails here
start = time.monotonic()
expect_text(screen, "Thank you")                  # retry: passes as soon as it is true
assert time.monotonic() - start < 1.0             # and does not waste a fixed sleep
try:
    expect_text(Screen(delay=1), "Thank you", timeout=0.1)
    raise SystemExit("should have failed")
except AssertionError as e:
    print(e)
```

CI recipe: build once, start the app with seeded data, run tests in parallel shards, record a trace on the first retry, upload traces and screenshots as artifacts, and report pass-on-retry as flaky rather than green ([[flaky-tests]]).

- **Login:** log in once through the UI in its own test; elsewhere reuse saved session state or a token from the API.
- **Third parties:** use the provider's sandbox in one test and stub it at the network boundary in the rest.
- **Email or SMS codes:** a test inbox API, or a fixed code for test accounts that exists only outside production.

## Trade-offs
- **Full stack vs stubbed backend:** the full stack finds integration bugs and is slow; a stubbed backend is quick and stable and can drift from the real API.
- **Shared staging vs environment per change:** staging is cheap and contended, and other people's changes break your run; ephemeral environments cost infrastructure and give a clean signal ([[platform-engineering-and-developer-platforms]]).
- **Before merge vs after:** run a small smoke set on each pull request and the full suite after merge or nightly, if the full set takes more than a few minutes.
- **All browsers vs one:** one engine on every change and the others on a schedule is usually enough, unless you rely on engine-specific features.
- **Visual tests:** find layout breakage nothing else does, and fail on font and rendering differences. Pin the environment and mask dynamic areas.

## Gotchas
- `sleep(3)` is both too long and too short. Wait for a condition.
- Tests that depend on the previous test's data cannot run in parallel or alone.
- Creating every precondition through the UI multiplies time and failure points.
- Asserting on wording marketing changes weekly; assert on roles, URLs and outcomes instead.
- One huge scenario covering ten features tells you little when it fails at step three.
- Production smoke tests that create real orders, emails or analytics events: mark test accounts and exclude them.
- Saved session files contain valid credentials. Keep them out of git and short-lived.
- Nobody owns the suite, so failures get ignored. Give each journey an owning team.

## Related
- [[testing-strategy-and-pyramid]] - how many E2E tests, relative to the rest.
- [[flaky-tests]] - finding and fixing nondeterminism.
- [[integration-and-contract-testing]] - cheaper checks between services.
- [[test-data-management]] - independent data per test.
- [[accessibility-basics]] - role and label locators work best on accessible markup.
- [[ci-cd-pipelines]] - where these suites run.

## References
- Playwright documentation: "Best Practices", "Authentication", "Trace viewer".
- Testing Library, "About Queries" (priority of accessible queries).
- Fowler, "PageObject"; Google Testing Blog, "Just Say No to More End-to-End Tests" (2015).
