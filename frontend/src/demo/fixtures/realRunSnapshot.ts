// A real run of the lease scenario (ADR 0113) on a scratch database, as
// GET /public/run returned it (ADR 0116). It holds no key. Tests read it so
// that every field the page shows comes from data the system produced.

export const realRunSnapshot = {
  "run": {
    "id": "b0e4df10-8277-4014-a2b9-1a9c74c7177d",
    "job_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
    "lease_id": "45438f86-41fb-4f50-8daa-142012b2cd37",
    "lease_length_seconds": 30,
    "job_created_at": "2026-12-12T04:54:37.660661Z",
    "lease_acquired_at": "2026-12-12T04:54:37.859335Z",
    "last_renewed_at": "2026-12-12T04:54:58.917143Z",
    "lease_expires_at": "2026-12-12T04:55:28.917143Z",
    "reclaimed_at": "2026-12-12T04:55:29.119307Z",
    "second_lease_acquired_at": "2026-12-12T04:55:30.222974Z",
    "completed_at": "2026-12-12T04:55:45.451960Z",
    "refused_at": "2026-12-12T04:55:45.522162Z",
    "stale_renew_status": 409,
    "stale_renew_body": "{\"detail\":\"Worker 'c7f5536c-f93c-4bb8-8ec6-ae7e9f6bc27a' does not own an active lease.\"}",
    "recorded_at": "2026-12-12T04:56:51.515063Z"
  },
  "job": {
    "id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
    "cpu_cores": 1,
    "memory_mib": 512,
    "vram_mib": 0,
    "priority": 0,
    "max_retries": 1,
    "retry_count": 1,
    "status": "COMPLETED",
    "assigned_node_id": "7377e73a-0d92-4ba1-803d-a1336971cd32",
    "submitted_at": "2026-12-12T04:54:37.644502Z",
    "started_at": "2026-12-12T04:55:35.208901Z",
    "completed_at": "2026-12-12T04:55:45.362434Z",
    "execution_timeout_seconds": 3600.0
  },
  "events": [
    {
      "id": "7a16c29a-381d-4d70-8edd-4923267a40a5",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "JobCompleted",
      "occurred_at": "2026-12-12T04:55:45.451960Z"
    },
    {
      "id": "23bd23fd-47a3-47b6-8a98-2c9ebf434d1b",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "LeaseReleased",
      "occurred_at": "2026-12-12T04:55:45.390677Z"
    },
    {
      "id": "7290be8a-12cd-4601-b93b-f94a770f610b",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "WorkerAssigned",
      "occurred_at": "2026-12-12T04:55:30.250789Z"
    },
    {
      "id": "5261257f-f716-4260-a137-d142577d52cf",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "LeaseAcquired",
      "occurred_at": "2026-12-12T04:55:30.222974Z"
    },
    {
      "id": "6a01e86c-a84d-4fad-ac44-75c9b996334e",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "JobScheduled",
      "occurred_at": "2026-12-12T04:55:30.191478Z"
    },
    {
      "id": "f0a7ddda-0806-49f4-829a-28ad550f22ef",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "JobReclaimed",
      "occurred_at": "2026-12-12T04:55:29.144318Z"
    },
    {
      "id": "2823a590-70d7-4006-930e-b03d0a579bdf",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "WorkerAssigned",
      "occurred_at": "2026-12-12T04:54:37.901162Z"
    },
    {
      "id": "32760df0-2a81-4d46-af18-acdf61c28a73",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "LeaseAcquired",
      "occurred_at": "2026-12-12T04:54:37.873858Z"
    },
    {
      "id": "ac3cc382-17ea-4182-962a-d817364b7384",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "JobScheduled",
      "occurred_at": "2026-12-12T04:54:37.839994Z"
    },
    {
      "id": "6769c09b-7e0d-4aea-bbbd-52cd095b3b90",
      "aggregate_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "aggregate_type": "Job",
      "event_type": "JobCreated",
      "occurred_at": "2026-12-12T04:54:37.660661Z"
    }
  ],
  "reclaims": [
    {
      "id": "706cba7a-a0a0-41f7-9478-2ece497d35db",
      "lease_id": "45438f86-41fb-4f50-8daa-142012b2cd37",
      "worker_id": "c7f5536c-f93c-4bb8-8ec6-ae7e9f6bc27a",
      "job_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "lease_acquired_at": "2026-12-12T04:54:37.859335Z",
      "lease_expires_at": "2026-12-12T04:55:28.917143Z",
      "reclaimed_at": "2026-12-12T04:55:29.119307Z",
      "recovered_by": "expired_lease"
    }
  ],
  "refusals": [
    {
      "id": "b7785f77-2218-4d00-97b0-143353d8254e",
      "lease_id": "45438f86-41fb-4f50-8daa-142012b2cd37",
      "worker_id": "c7f5536c-f93c-4bb8-8ec6-ae7e9f6bc27a",
      "job_id": "8d0add68-d8c3-45e8-b97f-da2b62a63d94",
      "operation": "renew",
      "reason": "no_active_lease",
      "refused_at": "2026-12-12T04:55:45.522162Z"
    }
  ],
  "nodes": [
    {
      "id": "d8daa410-03db-4bca-9e81-c9533f32e943",
      "name": "scenario-a",
      "capacity_cpu_cores": 4,
      "capacity_memory_mib": 8192,
      "capacity_vram_mib": 0,
      "available_cpu_cores": 4,
      "available_memory_mib": 8192,
      "available_vram_mib": 0,
      "last_seen_at": "2026-12-12T04:54:37.604641Z",
      "draining": false,
      "allocated_cpu_cores": 0,
      "allocated_memory_mib": 0,
      "allocated_vram_mib": 0
    },
    {
      "id": "7377e73a-0d92-4ba1-803d-a1336971cd32",
      "name": "scenario-b",
      "capacity_cpu_cores": 2,
      "capacity_memory_mib": 2048,
      "capacity_vram_mib": 0,
      "available_cpu_cores": 2,
      "available_memory_mib": 2048,
      "available_vram_mib": 0,
      "last_seen_at": "2026-12-12T04:55:30.128542Z",
      "draining": false,
      "allocated_cpu_cores": 0,
      "allocated_memory_mib": 0,
      "allocated_vram_mib": 0
    }
  ],
  "workers": [
    {
      "id": "ed395bb8-36b0-4d83-8dca-eb1d25d8b7d6",
      "node_id": "7377e73a-0d92-4ba1-803d-a1336971cd32",
      "status": "OFFLINE",
      "running_job_id": null,
      "last_seen_at": "2026-12-12T04:55:30.072436Z"
    },
    {
      "id": "c7f5536c-f93c-4bb8-8ec6-ae7e9f6bc27a",
      "node_id": "d8daa410-03db-4bca-9e81-c9533f32e943",
      "status": "OFFLINE",
      "running_job_id": null,
      "last_seen_at": "2026-12-12T04:54:37.562333Z"
    }
  ],
  "read_at": "2026-12-12T05:02:35.840284Z"
};
