import time
from uuid import uuid4

from locust import HttpUser, between, task


class ShortLinkUser(HttpUser):
    wait_time = between(1, 2)

    def on_start(self) -> None:
        self.codes: list[str] = []

    @task(3)
    def create_short_link(self) -> None:
        alias = f"load-{uuid4().hex[:8]}"
        response = self.client.post(
            "/api/links/shorten",
            json={
                "original_url": "https://example.com/load",
                "custom_alias": alias,
            },
            name="POST /api/links/shorten",
        )
        if response.status_code == 201:
            self.codes.append(alias)

    @task(5)
    def redirect_cached_link(self) -> None:
        if not self.codes:
            return
        code = self.codes[-1]
        self.client.get(
            f"/api/links/{code}",
            name="GET /api/links/{short_code}",
            allow_redirects=False,
        )

    @task(2)
    def stats_for_existing_link(self) -> None:
        if not self.codes:
            return
        code = self.codes[-1]
        self.client.get(
            f"/api/links/{code}/stats",
            name="GET /api/links/{short_code}/stats",
        )
