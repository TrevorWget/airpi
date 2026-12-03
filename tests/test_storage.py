from airpi.hardware.simulate import seed_history, simulated_climate
from airpi.storage import Store, csv_text


def test_wal_and_latest(tmp_path):
    store = Store(tmp_path / "air.sqlite")
    assert store.journal_mode().lower() == "wal"
    store.add(1_700_000_000, 800, 0.0, 50.0)
    latest = store.latest()
    assert latest is not None
    assert latest.co2_ppm == 800
    assert latest.temp_c == 0.0
    assert store.count() == 1
    store.close()


def test_history_buckets_and_stats(tmp_path):
    store = Store(tmp_path / "air.sqlite")
    start = 1_700_000_000
    store.add_many(
        [
            (start, 100, 10.0, 40.0),
            (start + 10, 200, 20.0, 50.0),
            (start + 20, 300, 30.0, 60.0),
        ]
    )
    points = store.history(start, start + 60, 60)
    assert len(points) == 1
    assert points[0].co2_ppm == 200
    stats = store.stats(start, start + 60)
    assert stats.count == 3
    assert stats.co2_min == 100
    assert stats.co2_max == 300
    assert stats.co2_avg == 200
    assert stats.temp_avg == 20
    assert store.history(start + 10, start, 60) == []
    store.close()


def test_retention_rolls_old_hours_and_csv_uses_them(tmp_path):
    store = Store(tmp_path / "air.sqlite")
    now = 1_700_000_000
    old = now - 3 * 86400
    # Two samples in one old hour, plus a recent one that must stay raw.
    store.add_many(
        [
            (old, 50, 10.0, 30.0),
            (old + 10, 70, 14.0, 40.0),
            (now - 60, 900, 22.0, 45.0),
        ]
    )
    result = store.maintain(now=now, raw_retention_days=1, rollup_retention_days=30)
    assert result["raw_deleted"] == 2
    assert store.count() == 1
    assert store.rollup_count() == 1
    # Running it again must not duplicate or drop the rollup.
    store.maintain(now=now, raw_retention_days=1, rollup_retention_days=30)
    assert store.rollup_count() == 1
    hour = (old // 3600) * 3600
    stats = store.stats(hour, now + 1)
    assert stats.co2_min == 50
    assert stats.co2_max == 900
    # (50+70) + 900 over 3 samples. The rolled hour keeps the sample count.
    assert stats.co2_avg == (50 + 70 + 900) / 3
    rows = store.export_rows(hour, now + 1)
    assert {row["source"] for row in rows} == {"raw", "hourly"}
    text = csv_text(rows)
    assert "co2_ppm" in text
    assert "900" in text
    hourly = next(row for row in rows if row["source"] == "hourly")
    assert hourly["co2_min"] == 50
    assert hourly["co2_max"] == 70
    assert hourly["temp_f"] == round((10 + 14) / 2 * 9 / 5 + 32, 2)
    store.close()


def test_zero_celsius_exports_as_32_fahrenheit(tmp_path):
    store = Store(tmp_path / "air.sqlite")
    store.add(1_700_000_100, 800, 0.0, 50.0)
    rows = store.export_rows(1_700_000_000, 1_700_000_200)
    assert rows[0]["temp_c"] == 0.0
    assert rows[0]["temp_f"] == 32.0
    assert rows[0]["humidity_pct"] == 50.0
    store.close()


def test_seed_history_is_queryable(tmp_path):
    store = Store(tmp_path / "air.sqlite")
    now = 1_700_000_000
    count = seed_history(store, now, days=1, step_s=3600)
    assert count == 24
    points = store.history(now - 86400, now + 1, 3600)
    assert len(points) == 24
    co2, temp, _hum = simulated_climate(now - 3600)
    match = next(point for point in points if point.timestamp == ((now - 3600) // 3600) * 3600)
    assert match.co2_ppm == co2
    assert match.temp_c == temp
    store.close()
