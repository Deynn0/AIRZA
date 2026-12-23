from __future__ import annotations

import asyncio
import csv
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.anomaly_repository import export_verified_to_evaluation_csv
from app.db.base import Base
from app.db.session import get_db
from app.main import app


class PostgresAndVerificationWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.SessionLocal = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        async def _init_schema() -> None:
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        asyncio.run(_init_schema())

        async def _override_get_db():
            async with self.SessionLocal() as session:
                yield session

        app.dependency_overrides[get_db] = _override_get_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        asyncio.run(self.engine.dispose())

    def test_persist_dedup_and_manual_verification_workflow(self) -> None:
        spike_payload = {
            "location": "Ahmedabad",
            "station_id": "openaq_5631",
            "timestamp": "2026-12-23T11:00:00+05:30",
            "latitude": 23.0026,
            "longitude": 72.5919,
            "pollutants": {
                "pm25": 245.0,
                "pm10": 320.0,
                "no2": 135.0,
                "co_mg": 3.4,
                "so2": 48.0,
            },
            "weather": {
                "temperature": 28.0,
                "humidity": 52.0,
                "wind_speed": 4.5,
            },
            "persist": True,
        }

        # 1. Detect & persist anomaly -> verification_status must start as 'pending'
        r1 = self.client.post("/api/v1/air-quality/anomaly-detection", json=spike_payload)
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["anomaly_detected"])
        self.assertFalse(r1.json()["is_confirmed_incident"])

        # 2. Repeat exact same scan -> deduplicated (still only 1 row in DB)
        r2 = self.client.post("/api/v1/air-quality/anomaly-detection", json=spike_payload)
        self.assertEqual(r2.status_code, 200)

        hist = self.client.get("/api/v1/anomalies/history?verification_status=pending")
        self.assertEqual(hist.status_code, 200)
        rows = hist.json()["data"]
        self.assertEqual(len(rows), 1)
        anomaly_id = rows[0]["id"]
        self.assertEqual(rows[0]["verification_status"], "pending")
        self.assertFalse(rows[0]["is_confirmed_incident"])

        # 3. Missing evidence must fail with 422
        bad_verify = self.client.patch(
            f"/api/v1/anomalies/{anomaly_id}/verify",
            json={
                "verification_status": "verified",
                "verification_label": "verified_pollution_event",
                "verification_evidence": "",
            },
        )
        self.assertEqual(bad_verify.status_code, 422)

        # 4. Mismatched status/label ('rejected' + 'verified_pollution_event') -> 422
        bad_combo = self.client.patch(
            f"/api/v1/anomalies/{anomaly_id}/verify",
            json={
                "verification_status": "rejected",
                "verification_label": "verified_pollution_event",
                "verification_evidence": "CPCB check",
            },
        )
        self.assertEqual(bad_combo.status_code, 422)

        # 5. Valid human verification as verified_pollution_event
        ok_verify = self.client.patch(
            f"/api/v1/anomalies/{anomaly_id}/verify",
            json={
                "verification_status": "verified",
                "verification_label": "verified_pollution_event",
                "verification_evidence": "GPCB Vatva industrial fire alert 2026-12-23",
                "verification_notes": "Confirmed cross-station smoke plume",
                "verified_by": "qa_reviewer_1",
            },
        )
        self.assertEqual(ok_verify.status_code, 200)
        verified_row = ok_verify.json()["anomaly"]
        self.assertEqual(verified_row["verification_status"], "verified")
        self.assertEqual(verified_row["verification_label"], "verified_pollution_event")
        self.assertTrue(verified_row["is_confirmed_incident"])
        self.assertEqual(verified_row["verified_by"], "qa_reviewer_1")
        self.assertIsNotNone(verified_row["verified_at"])

        # 6. Pending filter should now be empty; verified filter should have 1
        self.assertEqual(
            len(self.client.get("/api/v1/anomalies/history?verification_status=pending").json()["data"]),
            0,
        )
        self.assertEqual(
            len(self.client.get("/api/v1/anomalies/history?verification_status=verified").json()["data"]),
            1,
        )

        # 7. Persist a second anomaly (left pending) and verify export excludes pending
        second_payload = dict(spike_payload)
        second_payload["timestamp"] = "2026-12-23T15:00:00+05:30"
        self.assertEqual(
            self.client.post("/api/v1/air-quality/anomaly-detection", json=second_payload).status_code,
            200,
        )

        async def _export_test() -> dict:
            with tempfile.TemporaryDirectory() as tmpdir:
                out_csv = Path(tmpdir) / "verified_anomalies.csv"
                async with self.SessionLocal() as session:
                    summary = await export_verified_to_evaluation_csv(
                        session, city_slug="ahmedabad", output_path=out_csv
                    )
                    with out_csv.open("r", encoding="utf-8", newline="") as f:
                        exported_rows = list(csv.DictReader(f))
                    return {"summary": summary, "rows": exported_rows}

        exp = asyncio.run(_export_test())
        self.assertEqual(exp["summary"]["exported_count"], 1)
        self.assertEqual(len(exp["rows"]), 1)
        self.assertEqual(exp["rows"][0]["label"], "verified_pollution_event")

        # 8. Rejecting a false positive sets label='normal' and is_confirmed_incident=False
        pending_id = self.client.get(
            "/api/v1/anomalies/history?verification_status=pending"
        ).json()["data"][0]["id"]
        rej = self.client.patch(
            f"/api/v1/anomalies/{pending_id}/verify",
            json={
                "verification_status": "rejected",
                "verification_label": "normal",
                "verification_evidence": "Local calibration log confirmed normal baseline",
                "verified_by": "qa_reviewer_1",
            },
        )
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["anomaly"]["verification_status"], "rejected")
        self.assertFalse(rej.json()["anomaly"]["is_confirmed_incident"])


if __name__ == "__main__":
    unittest.main()
