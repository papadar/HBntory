"""Sign-in rate limiting. Run from backoffice/: python -m unittest discover -s tests -v"""
from datetime import timedelta
from unittest.mock import patch

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import ratelimit
from app.models import LoginFailure
from base import PASSWORD, AppTestCase

LIMIT_MESSAGE = b"Too many failed sign-in attempts"


class LoginRateLimitTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.app.config.update(LOGIN_MAX_FAILURES_PER_USER=5, LOGIN_MAX_FAILURES_PER_IP=20,
                               LOGIN_FAILURE_WINDOW=900)

    def attempt(self, username="alice", password="wrong-password", ip="10.0.0.1", client=None):
        client = client or self.app.test_client()
        return client.post("/login", data={"username": username, "password": password},
                           environ_base={"REMOTE_ADDR": ip})

    def fail(self, times, **kwargs):
        for _ in range(times):
            self.assertEqual(self.attempt(**kwargs).status_code, 401)

    def failures(self):
        with Session(self.engine) as s:
            return s.scalar(select(func.count()).select_from(LoginFailure))

    def test_account_is_limited_after_too_many_failures_even_with_the_right_password(self):
        self.fail(5)
        client = self.app.test_client()
        response = self.attempt(password=PASSWORD, client=client)
        self.assertEqual(response.status_code, 429)
        self.assertIn(LIMIT_MESSAGE, response.data)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.assertNotIn(b"Invalid username or password", response.data)
        self.assertEqual(client.get("/").status_code, 302)  # still not signed in

    def test_limited_attempts_are_not_recorded(self):
        self.fail(5)
        for _ in range(3):
            self.assertEqual(self.attempt().status_code, 429)
        self.assertEqual(self.failures(), 5)

    def test_limit_is_per_username_and_ip(self):
        self.fail(5)
        self.assertEqual(self.attempt(username="bob", password=PASSWORD).status_code, 302)  # other account
        self.assertEqual(self.attempt(password=PASSWORD, ip="10.0.0.2").status_code, 302)   # other address

    def test_capitals_in_the_username_count_as_the_same_account(self):
        self.fail(3, username="Alice")
        self.fail(2, username="ALICE")
        self.assertEqual(self.attempt(username="alice", password=PASSWORD).status_code, 429)

    def test_unknown_usernames_are_limited_the_same_way(self):
        self.fail(5, username="ghost")
        response = self.attempt(username="ghost")
        self.assertEqual(response.status_code, 429)
        self.assertIn(LIMIT_MESSAGE, response.data)

    def test_one_address_trying_many_usernames_is_limited(self):
        for i in range(20):
            self.assertEqual(self.attempt(username=f"user{i}").status_code, 401)
        self.assertEqual(self.attempt(username="alice", password=PASSWORD).status_code, 429)
        self.assertEqual(self.attempt(username="alice", password=PASSWORD, ip="10.0.0.9").status_code, 302)

    def test_successful_sign_in_clears_that_accounts_failures(self):
        self.fail(4)
        self.assertEqual(self.attempt(password=PASSWORD).status_code, 302)
        self.fail(4)  # counting starts again
        self.assertEqual(self.attempt(password=PASSWORD).status_code, 302)

    def test_limit_lifts_when_the_window_passes(self):
        self.fail(5)
        self.assertEqual(self.attempt(password=PASSWORD).status_code, 429)
        later = ratelimit._now() + timedelta(seconds=901)
        with patch.object(ratelimit, "_now", return_value=later):
            self.assertEqual(self.attempt(password=PASSWORD).status_code, 302)

    def test_old_failures_are_pruned(self):
        self.fail(3)
        later = ratelimit._now() + timedelta(seconds=901)
        with patch.object(ratelimit, "_now", return_value=later):
            self.fail(1, username="bob")
        self.assertEqual(self.failures(), 1)

    def test_retry_after_counts_down_from_the_oldest_failure_that_matters(self):
        self.fail(5)
        later = ratelimit._now() + timedelta(seconds=600)
        with patch.object(ratelimit, "_now", return_value=later):
            response = self.attempt()
        self.assertEqual(response.status_code, 429)
        self.assertLessEqual(int(response.headers["Retry-After"]), 300)
        self.assertIn(b"Try again in 5 minutes", response.data)
