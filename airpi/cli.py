"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import replace
from pathlib import Path

from airpi import __version__
from airpi.app import build_runtime, run
from airpi.config import default_config, load_config, save_config


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="airpi", description="Desk CO2 monitor for a Raspberry Pi Zero 2 W.")
    parser.add_argument("--config", type=Path, help="TOML config file. Defaults to /etc/airpi/config.toml or ./config.toml.")
    parser.add_argument("--simulate", action="store_true", help="Run without GPIO, I2C, or SPI. Use this on a laptop.")
    parser.add_argument("--init-config", type=Path, help="Write a default config file and exit.")
    parser.add_argument("--storage-path", type=Path, help="Database path used with --init-config.")
    parser.add_argument("--render-samples", type=Path, help="Write 240x240 sample screens and exit.")
    parser.add_argument("--web-port", type=int, help="Override the web port for this process.")
    parser.add_argument("--version", action="version", version=f"airpi {__version__}")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=os.environ.get("AIRPI_LOG", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.init_config is not None:
        config = default_config()
        if args.storage_path is not None:
            config = replace(config, storage=replace(config.storage, path=str(args.storage_path)))
        save_config(args.init_config, config)
        print(args.init_config)
        return

    if args.render_samples is not None:
        from airpi.render.samples import write_samples

        written = write_samples(args.render_samples)
        for path in written:
            print(path)
        return

    path, exists = resolve_config_path(args.config)
    if exists:
        try:
            config = load_config(path)
        except Exception as exc:
            print(f"Could not read {path}: {exc}", file=sys.stderr)
            raise SystemExit(2) from exc
    else:
        config = default_config()
        logging.getLogger("airpi").info("No config at %s; using defaults until you save from the web UI", path)
    if args.web_port is not None:
        config = replace(config, device=replace(config.device, web_port=args.web_port))
    runtime = build_runtime(config, simulate=args.simulate, config_path=path)
    try:
        run(runtime, seed_demo=args.simulate)
    except KeyboardInterrupt:
        runtime.stop.set()


def resolve_config_path(explicit: Path | None) -> tuple[Path, bool]:
    if explicit is not None:
        return explicit, explicit.exists()
    env = os.environ.get("AIRPI_CONFIG")
    if env:
        path = Path(env)
        return path, path.exists()
    etc = Path("/etc/airpi/config.toml")
    if etc.exists():
        return etc, True
    local = Path.cwd() / "config.toml"
    return local, local.exists()
