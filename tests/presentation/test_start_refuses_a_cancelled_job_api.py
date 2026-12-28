import time

from fastapi.testclient import TestClient

from app.presentation.api import app


def test_starting_a_job_cancelled_after_assignment_answers_409() -> None:
    """
    ADR 0130: a job cancelled after it was handed to a worker cannot be
    started. The start answers 409 with the reason, which the agent treats
    as a stale view and does not run the job. The worker holds no job
    afterwards and the job stays CANCELLED.
    """
    with TestClient(app) as client:
        node_id = client.post(
            "/nodes",
            json={"cpu_cores": 8, "memory_mib": 16384, "vram_mib": 8192},
        ).json()["id"]
        assert client.post(f"/nodes/{node_id}/heartbeat").status_code == 200
        worker_id = client.post(
            "/workers",
            json={"node_id": node_id, "managed_by": "AGENT"},
        ).json()["id"]
        job_id = client.post(
            "/jobs",
            json={"cpu_cores": 2, "memory_mib": 2048, "vram_mib": 0},
        ).json()["id"]

        deadline = time.monotonic() + 10.0
        worker_body = None
        while time.monotonic() < deadline:
            worker_body = client.get(f"/workers/{worker_id}").json()
            if worker_body["running_job"] is not None:
                break
            time.sleep(0.05)
        else:
            raise AssertionError(
                f"Worker never held the job within 10 seconds: {worker_body}"
            )

        cancel = client.post(f"/jobs/{job_id}/cancel")
        assert cancel.status_code == 200
        assert cancel.json()["status"] == "CANCELLED"

        start = client.post(f"/workers/{worker_id}/jobs/{job_id}/start")
        assert start.status_code == 409
        assert "cancelled" in start.json()["detail"]

        assert client.get(f"/workers/{worker_id}").json()["running_job"] is None
        assert client.get(f"/jobs/{job_id}").json()["status"] == "CANCELLED"
