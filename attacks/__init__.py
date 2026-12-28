"""The three attacks. Each one starts from fresh data and can be run alone."""

from attacks import bad_work, fake_reviews, impersonation

ATTACKS = {
    "impersonation": impersonation.run,
    "fake-reviews": fake_reviews.run,
    "bad-work": bad_work.run,
}
