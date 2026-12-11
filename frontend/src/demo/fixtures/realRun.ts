// A real run of the lease scenario (ADR 0113) on a scratch database, as the
// public routes returned it (ADR 0102, ADR 0114). It holds no key. Tests read
// it so that every field the page shows comes from data the system produced.

export const realRun = {
  "nodes": [
    {
      "id": "9a269ae2-4b09-49a1-89f3-ad5e3edd63d9",
      "name": "scenario-a",
      "capacity_cpu_cores": 4,
      "capacity_memory_mib": 8192,
      "capacity_vram_mib": 0,
      "available_cpu_cores": 4,
      "available_memory_mib": 8192,
      "available_vram_mib": 0,
      "last_seen_at": "2026-12-10T09:35:40.616148Z",
      "draining": false,
      "allocated_cpu_cores": 0,
      "allocated_memory_mib": 0,
      "allocated_vram_mib": 0
    },
    {
      "id": "fa3cf981-8cdd-4a12-97ec-731c2e2df3e2",
      "name": "scenario-b",
      "capacity_cpu_cores": 2,
      "capacity_memory_mib": 2048,
      "capacity_vram_mib": 0,
      "available_cpu_cores": 2,
      "available_memory_mib": 2048,
      "available_vram_mib": 0,
      "last_seen_at": "2026-12-10T09:36:32.736044Z",
      "draining": false,
      "allocated_cpu_cores": 0,
      "allocated_memory_mib": 0,
      "allocated_vram_mib": 0
    }
  ],
  "jobs": [
    {
      "id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "cpu_cores": 1,
      "memory_mib": 512,
      "vram_mib": 0,
      "priority": 0,
      "max_retries": 1,
      "retry_count": 1,
      "status": "COMPLETED",
      "assigned_node_id": "fa3cf981-8cdd-4a12-97ec-731c2e2df3e2",
      "submitted_at": "2026-12-10T09:35:40.669892Z",
      "started_at": "2026-12-10T09:36:37.810529Z",
      "completed_at": "2026-12-10T09:36:47.969554Z",
      "execution_timeout_seconds": 3600.0
    }
  ],
  "workers": [
    {
      "id": "bdc4c58e-7461-491a-bf1a-073e2d6cccda",
      "node_id": "9a269ae2-4b09-49a1-89f3-ad5e3edd63d9",
      "status": "OFFLINE",
      "running_job_id": null,
      "last_seen_at": "2026-12-10T09:35:40.566714Z"
    },
    {
      "id": "5c78b78a-644c-42d9-8eb4-654dd01a392c",
      "node_id": "fa3cf981-8cdd-4a12-97ec-731c2e2df3e2",
      "status": "IDLE",
      "running_job_id": null,
      "last_seen_at": "2026-12-10T09:36:32.707295Z"
    }
  ],
  "leases": [],
  "events": [
    {
      "id": "dfef4e05-ed9d-4c1e-8dfb-7d98cd5db74b",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "JobCreated",
      "occurred_at": "2026-12-10T09:35:40.686476Z"
    },
    {
      "id": "a1da85a1-72f3-4d45-9624-f51ae1ce4da5",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "JobScheduled",
      "occurred_at": "2026-12-10T09:35:40.923697Z"
    },
    {
      "id": "6da4cc8b-bee7-40ee-a1fc-8508cd8875f7",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "LeaseAcquired",
      "occurred_at": "2026-12-10T09:35:40.967921Z"
    },
    {
      "id": "0e4b9b12-bb32-48ab-9a6f-435b519e88e9",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "WorkerAssigned",
      "occurred_at": "2026-12-10T09:35:40.999904Z"
    },
    {
      "id": "7a35ca2c-4296-4183-bbac-eb7e442d7ae7",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "JobReclaimed",
      "occurred_at": "2026-12-10T09:36:32.068111Z"
    },
    {
      "id": "30f7a300-6d2d-441e-ba3f-87a4246c3281",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "JobScheduled",
      "occurred_at": "2026-12-10T09:36:33.109037Z"
    },
    {
      "id": "211a01e0-e7ce-4be9-86db-60a9b636b494",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "LeaseAcquired",
      "occurred_at": "2026-12-10T09:36:33.136791Z"
    },
    {
      "id": "e76b5cb8-62f0-4ad9-b852-2c3bb81c2efd",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "WorkerAssigned",
      "occurred_at": "2026-12-10T09:36:33.160937Z"
    },
    {
      "id": "2629d06d-5d4c-4349-9175-fbd9b8ab8038",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "LeaseReleased",
      "occurred_at": "2026-12-10T09:36:48.000353Z"
    },
    {
      "id": "93523958-2034-470a-a25d-0a044ede2773",
      "aggregate_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "aggregate_type": "Job",
      "event_type": "JobCompleted",
      "occurred_at": "2026-12-10T09:36:48.071003Z"
    }
  ],
  "lease-reclaims": [
    {
      "id": "d18ea094-9b3a-4476-a525-3653bab2e421",
      "lease_id": "78f0cf56-953d-482a-b5ad-22331217b5c7",
      "worker_id": "bdc4c58e-7461-491a-bf1a-073e2d6cccda",
      "job_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "lease_acquired_at": "2026-12-10T09:35:40.948735Z",
      "lease_expires_at": "2026-12-10T09:36:31.940737Z",
      "reclaimed_at": "2026-12-10T09:36:32.054290Z",
      "recovered_by": "expired_lease"
    }
  ],
  "lease-refusals": [
    {
      "id": "2dcff6d6-00b9-4550-b67c-5b923feabeeb",
      "lease_id": "78f0cf56-953d-482a-b5ad-22331217b5c7",
      "worker_id": "bdc4c58e-7461-491a-bf1a-073e2d6cccda",
      "job_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "operation": "renew",
      "reason": "no_active_lease",
      "refused_at": "2026-12-10T09:36:48.151121Z"
    }
  ],
  "scenario-runs": [
    {
      "id": "5d7bcc15-aa12-4662-9a1e-419259cb2d29",
      "job_id": "f7c408cf-569a-44e4-a95a-dec4109a61f1",
      "lease_id": "78f0cf56-953d-482a-b5ad-22331217b5c7",
      "lease_length_seconds": 30,
      "job_created_at": "2026-12-10T09:35:40.686476Z",
      "lease_acquired_at": "2026-12-10T09:35:40.948735Z",
      "last_renewed_at": "2026-12-10T09:36:01.940737Z",
      "lease_expires_at": "2026-12-10T09:36:31.940737Z",
      "reclaimed_at": "2026-12-10T09:36:32.054290Z",
      "second_lease_acquired_at": "2026-12-10T09:36:33.136791Z",
      "completed_at": "2026-12-10T09:36:48.071003Z",
      "refused_at": "2026-12-10T09:36:48.151121Z",
      "stale_renew_status": 409,
      "stale_renew_body": "{\"detail\":\"Worker 'bdc4c58e-7461-491a-bf1a-073e2d6cccda' does not own an active lease.\"}",
      "recorded_at": "2026-12-10T09:36:48.450976Z"
    }
  ]
} as const;
