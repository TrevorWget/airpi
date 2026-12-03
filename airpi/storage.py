"""SQLite history.

Raw SCD41 samples are stored as integer unix timestamps. WAL mode with
NORMAL synchronous keeps the writes sequential, which is the gentle pattern
for an SD card. Once samples are older than ``raw_retention_days`` they are
collapsed into hourly rollups and the raw rows are deleted. Rollups are kept
for ``rollup_retention_days``.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from airpi.units import c_to_f


@dataclass(frozen=True)
class Point:
    timestamp: int
    co2_ppm: float
    temp_c: float
    humidity_pct: float


@dataclass(frozen=True)
class Stats:
    count: int
    samples: int
    co2_min: float | None
    co2_max: float | None
    co2_avg: float | None
    temp_min: float | None
    temp_max: float | None
    temp_avg: float | None
    humidity_min: float | None
    humidity_max: float | None
    humidity_avg: float | None


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._setup()

    def _setup(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                PRAGMA temp_store=MEMORY;
                PRAGMA busy_timeout=3000;
                CREATE TABLE IF NOT EXISTS readings (
                    timestamp INTEGER PRIMARY KEY,
                    co2_ppm INTEGER NOT NULL,
                    temp_c REAL NOT NULL,
                    humidity_pct REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rollups (
                    timestamp INTEGER PRIMARY KEY,
                    co2_avg REAL NOT NULL,
                    co2_min INTEGER NOT NULL,
                    co2_max INTEGER NOT NULL,
                    temp_avg REAL NOT NULL,
                    temp_min REAL NOT NULL,
                    temp_max REAL NOT NULL,
                    humidity_avg REAL NOT NULL,
                    humidity_min REAL NOT NULL,
                    humidity_max REAL NOT NULL,
                    samples INTEGER NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.commit()
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.DatabaseError:
                pass
            self._conn.close()

    def journal_mode(self) -> str:
        with self._lock:
            row = self._conn.execute("PRAGMA journal_mode").fetchone()
            return str(row[0])

    def add(self, timestamp: float, co2_ppm: int, temp_c: float, humidity_pct: float) -> None:
        self.add_many([(timestamp, co2_ppm, temp_c, humidity_pct)])

    def add_many(self, rows: list[tuple[float, int, float, float]] | tuple) -> None:
        payload = [
            (int(timestamp), int(co2_ppm), float(temp_c), float(humidity_pct))
            for timestamp, co2_ppm, temp_c, humidity_pct in rows
        ]
        if not payload:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO readings (timestamp, co2_ppm, temp_c, humidity_pct)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(timestamp) DO UPDATE SET
                    co2_ppm = excluded.co2_ppm,
                    temp_c = excluded.temp_c,
                    humidity_pct = excluded.humidity_pct
                """,
                payload,
            )
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM readings").fetchone()
            return int(row[0])

    def rollup_count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM rollups").fetchone()
            return int(row[0])

    def latest(self) -> Point | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT timestamp, co2_ppm, temp_c, humidity_pct FROM readings ORDER BY timestamp DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return Point(int(row[0]), float(row[1]), float(row[2]), float(row[3]))

    def history(self, start: int, end: int, bucket_s: int) -> list[Point]:
        """Averaged points in ``[start, end)``, bucketed to at most one row per ``bucket_s``."""
        if end <= start:
            return []
        bucket = max(1, int(bucket_s))
        with self._lock:
            raw_rows = self._conn.execute(
                """
                SELECT (timestamp / ?) * ? AS bucket,
                       AVG(co2_ppm), AVG(temp_c), AVG(humidity_pct)
                FROM readings
                WHERE timestamp >= ? AND timestamp < ?
                GROUP BY bucket
                ORDER BY bucket
                """,
                (bucket, bucket, int(start), int(end)),
            ).fetchall()
            roll_rows = self._conn.execute(
                """
                SELECT timestamp, co2_avg, temp_avg, humidity_avg, samples
                FROM rollups
                WHERE timestamp >= ? AND timestamp < ?
                ORDER BY timestamp
                """,
                (int(start), int(end)),
            ).fetchall()

        points: dict[int, Point] = {}
        roll_acc: dict[int, list[float]] = {}
        for ts, co2, temp, hum, samples in roll_rows:
            key = (int(ts) // bucket) * bucket
            slot = roll_acc.setdefault(key, [0.0, 0.0, 0.0, 0.0])
            weight = float(samples or 1)
            slot[0] += float(co2) * weight
            slot[1] += float(temp) * weight
            slot[2] += float(hum) * weight
            slot[3] += weight
        for key, (co2_w, temp_w, hum_w, weight) in roll_acc.items():
            if weight <= 0:
                continue
            points[key] = Point(key, co2_w / weight, temp_w / weight, hum_w / weight)
        # Raw samples win when an hour still has them.
        for bucket_ts, co2, temp, hum in raw_rows:
            points[int(bucket_ts)] = Point(int(bucket_ts), float(co2), float(temp), float(hum))
        return [points[key] for key in sorted(points)]

    def stats(self, start: int, end: int) -> Stats:
        if end <= start:
            return _empty_stats()
        with self._lock:
            raw = self._conn.execute(
                """
                SELECT COUNT(*),
                       MIN(co2_ppm), MAX(co2_ppm), SUM(co2_ppm),
                       MIN(temp_c), MAX(temp_c), SUM(temp_c),
                       MIN(humidity_pct), MAX(humidity_pct), SUM(humidity_pct)
                FROM readings
                WHERE timestamp >= ? AND timestamp < ?
                """,
                (int(start), int(end)),
            ).fetchone()
            roll = self._conn.execute(
                """
                SELECT COALESCE(SUM(samples), 0),
                       MIN(co2_min), MAX(co2_max), COALESCE(SUM(co2_avg * samples), 0),
                       MIN(temp_min), MAX(temp_max), COALESCE(SUM(temp_avg * samples), 0),
                       MIN(humidity_min), MAX(humidity_max), COALESCE(SUM(humidity_avg * samples), 0)
                FROM rollups
                WHERE timestamp >= ? AND timestamp < ?
                """,
                (int(start), int(end)),
            ).fetchone()
        raw_n = int(raw[0] or 0)
        roll_n = int(roll[0] or 0)
        total = raw_n + roll_n
        if total == 0:
            return _empty_stats()
        co2_min = _min(raw[1], roll[1])
        co2_max = _max(raw[2], roll[2])
        temp_min = _min(raw[4], roll[4])
        temp_max = _max(raw[5], roll[5])
        hum_min = _min(raw[7], roll[7])
        hum_max = _max(raw[8], roll[8])
        co2_sum = float(raw[3] or 0) + float(roll[3] or 0)
        temp_sum = float(raw[6] or 0) + float(roll[6] or 0)
        hum_sum = float(raw[9] or 0) + float(roll[9] or 0)
        return Stats(
            count=total,
            samples=total,
            co2_min=co2_min,
            co2_max=co2_max,
            co2_avg=co2_sum / total,
            temp_min=temp_min,
            temp_max=temp_max,
            temp_avg=temp_sum / total,
            humidity_min=hum_min,
            humidity_max=hum_max,
            humidity_avg=hum_sum / total,
        )

    def maintain(self, *, now: float, raw_retention_days: int, rollup_retention_days: int) -> dict[str, int]:
        """Collapse old raw rows into hourly rollups and drop expired rollups."""
        raw_cutoff = int(now) - int(raw_retention_days) * 86400
        roll_cutoff = int(now) - int(rollup_retention_days) * 86400
        rolled = 0
        deleted_raw = 0
        deleted_roll = 0
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT (timestamp / 3600) * 3600 AS hour,
                       AVG(co2_ppm), MIN(co2_ppm), MAX(co2_ppm),
                       AVG(temp_c), MIN(temp_c), MAX(temp_c),
                       AVG(humidity_pct), MIN(humidity_pct), MAX(humidity_pct),
                       COUNT(*)
                FROM readings
                WHERE timestamp < ?
                GROUP BY hour
                """,
                (raw_cutoff,),
            ).fetchall()
            for row in rows:
                self._upsert_rollup(
                    int(row[0]),
                    float(row[1]),
                    int(row[2]),
                    int(row[3]),
                    float(row[4]),
                    float(row[5]),
                    float(row[6]),
                    float(row[7]),
                    float(row[8]),
                    float(row[9]),
                    int(row[10]),
                )
                rolled += 1
            cursor = self._conn.execute("DELETE FROM readings WHERE timestamp < ?", (raw_cutoff,))
            deleted_raw = cursor.rowcount if cursor.rowcount is not None else 0
            cursor = self._conn.execute("DELETE FROM rollups WHERE timestamp < ?", (roll_cutoff,))
            deleted_roll = cursor.rowcount if cursor.rowcount is not None else 0
            self._conn.commit()
            try:
                self._conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except sqlite3.DatabaseError:
                pass
        return {"hours": rolled, "raw_deleted": int(deleted_raw), "rollups_deleted": int(deleted_roll)}

    def _upsert_rollup(
        self,
        hour: int,
        co2_avg: float,
        co2_min: int,
        co2_max: int,
        temp_avg: float,
        temp_min: float,
        temp_max: float,
        hum_avg: float,
        hum_min: float,
        hum_max: float,
        samples: int,
    ) -> None:
        existing = self._conn.execute("SELECT * FROM rollups WHERE timestamp = ?", (hour,)).fetchone()
        if existing is not None:
            old_n = int(existing["samples"])
            new_n = old_n + int(samples)
            co2_avg = (float(existing["co2_avg"]) * old_n + co2_avg * samples) / new_n
            temp_avg = (float(existing["temp_avg"]) * old_n + temp_avg * samples) / new_n
            hum_avg = (float(existing["humidity_avg"]) * old_n + hum_avg * samples) / new_n
            co2_min = min(int(existing["co2_min"]), co2_min)
            co2_max = max(int(existing["co2_max"]), co2_max)
            temp_min = min(float(existing["temp_min"]), temp_min)
            temp_max = max(float(existing["temp_max"]), temp_max)
            hum_min = min(float(existing["humidity_min"]), hum_min)
            hum_max = max(float(existing["humidity_max"]), hum_max)
            samples = new_n
        self._conn.execute(
            """
            INSERT INTO rollups (
                timestamp, co2_avg, co2_min, co2_max,
                temp_avg, temp_min, temp_max,
                humidity_avg, humidity_min, humidity_max, samples
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(timestamp) DO UPDATE SET
                co2_avg = excluded.co2_avg,
                co2_min = excluded.co2_min,
                co2_max = excluded.co2_max,
                temp_avg = excluded.temp_avg,
                temp_min = excluded.temp_min,
                temp_max = excluded.temp_max,
                humidity_avg = excluded.humidity_avg,
                humidity_min = excluded.humidity_min,
                humidity_max = excluded.humidity_max,
                samples = excluded.samples
            """,
            (hour, co2_avg, co2_min, co2_max, temp_avg, temp_min, temp_max, hum_avg, hum_min, hum_max, samples),
        )

    def export_rows(self, start: int, end: int) -> list[dict[str, object]]:
        """Raw samples plus hourly rollups, oldest first.

        An hour that still has raw samples is exported from those samples only,
        so a rolled-up hour is never repeated.
        """
        with self._lock:
            raw = self._conn.execute(
                """
                SELECT timestamp, co2_ppm, temp_c, humidity_pct
                FROM readings
                WHERE timestamp >= ? AND timestamp < ?
                ORDER BY timestamp
                """,
                (int(start), int(end)),
            ).fetchall()
            rolls = self._conn.execute(
                """
                SELECT timestamp, co2_avg, co2_min, co2_max, temp_avg, humidity_avg
                FROM rollups
                WHERE timestamp >= ? AND timestamp < ?
                ORDER BY timestamp
                """,
                (int(start), int(end)),
            ).fetchall()
        rows: list[dict[str, object]] = []
        for row in raw:
            rows.append(
                _csv_row(int(row[0]), float(row[1]), float(row[1]), float(row[1]), float(row[2]), float(row[3]), "raw")
            )
        raw_hours = {(int(row[0]) // 3600) * 3600 for row in raw}
        for row in rolls:
            hour = int(row[0])
            if hour in raw_hours:
                continue
            rows.append(
                _csv_row(hour, float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5]), "hourly")
            )
        rows.sort(key=lambda item: int(item["timestamp_unix"]))  # type: ignore[arg-type]
        return rows


def _csv_row(
    timestamp: int,
    co2: float,
    co2_min: float,
    co2_max: float,
    temp_c: float,
    humidity: float,
    source: str,
) -> dict[str, object]:
    moment = datetime.fromtimestamp(timestamp, timezone.utc).astimezone()
    return {
        "timestamp_unix": timestamp,
        "timestamp": moment.isoformat(timespec="seconds"),
        "co2_ppm": round(co2, 1) if source == "hourly" else int(round(co2)),
        "co2_min": int(round(co2_min)),
        "co2_max": int(round(co2_max)),
        "temp_c": round(temp_c, 2),
        "temp_f": round(c_to_f(temp_c), 2),
        "humidity_pct": round(humidity, 2),
        "source": source,
    }


def csv_text(rows: list[dict[str, object]]) -> str:
    header = "timestamp,co2_ppm,co2_min,co2_max,temp_c,temp_f,humidity_pct,source"
    lines = [header]
    for row in rows:
        lines.append(
            ",".join(
                [
                    str(row["timestamp"]),
                    str(row["co2_ppm"]),
                    str(row["co2_min"]),
                    str(row["co2_max"]),
                    str(row["temp_c"]),
                    str(row["temp_f"]),
                    str(row["humidity_pct"]),
                    str(row["source"]),
                ]
            )
        )
    return "\ufeff" + "\n".join(lines) + "\n"


def _empty_stats() -> Stats:
    return Stats(0, 0, None, None, None, None, None, None, None, None, None)


def _min(left: float | None, right: float | None) -> float | None:
    values = [float(item) for item in (left, right) if item is not None]
    if not values:
        return None
    return min(values)


def _max(left: float | None, right: float | None) -> float | None:
    values = [float(item) for item in (left, right) if item is not None]
    if not values:
        return None
    return max(values)
