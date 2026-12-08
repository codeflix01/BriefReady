"""Shared pytest fixtures for BriefReady test suite."""

from __future__ import annotations

import pytest

from app.security.auth import rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    """Keep production sliding-window rate limiting intact while isolating test client IPs per test."""
    rate_limiter._buckets.clear()
    yield
    rate_limiter._buckets.clear()
