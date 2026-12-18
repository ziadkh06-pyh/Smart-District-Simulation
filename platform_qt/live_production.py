"""Production controller factory for the Qt live viewer (Phase 4, Stage 5).

Constructing the returned factory does nothing; calling it (only from
the viewer page's Start action, via the bridge) mirrors the accepted
Tk workflow exactly:

- profile locked to ``j2_accepted_v5`` (Smart Signals),
- passenger demand generated synchronously at Start with a fresh
  randomized, recorded seed (``respect_service_cutoffs=False``,
  effective profile via the shared demand helper),
- ``SumoLiveController`` created with those settings; its own worker
  thread retains sole ownership of SUMO/TraCI.

All viewer/worker modules are loaded lazily inside the factory call
through the Stage-1 bundle loaders, so importing this module loads no
TraCI and constructs nothing.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any, Callable

from ._bundle import load_viewer_module
from .scenario_definitions import (
    BASE_ROUTE_SCENARIO_ID,
    BASE_PASSENGER_RATES_PER_MIN,
    build_scenario_configuration,
)


def make_production_controller_factory(
    *,
    scenario: str = "F3",
    shared: dict[str, Any] | None = None,
    speed_provider: Callable[[], str] | None = None,
    end_s: int = 7200,
    initial_seed: int = 42,
    scenario_config: dict[str, Any] | None = None,
) -> Callable[[], Any]:
    """Return a zero-arg factory creating the real controller on Start."""

    def factory() -> Any:
        profiles = load_viewer_module("network_profiles")
        demand_mod = load_viewer_module("sumo_passenger_demand")
        worker = load_viewer_module("sumo_live_worker")

        profile = profiles.get_network_profile(profiles.DEFAULT_PROFILE_ID)
        increase_percent = int((scenario_config or {}).get("increase_percent", 0))
        effective = build_scenario_configuration(
            scenario, increase_percent, profile_id=profile.profile_id, end_s=int(end_s)
        )
        base_route_scenario = BASE_ROUTE_SCENARIO_ID
        demand_seed = secrets.randbelow(2_147_483_648)
        run_dir = worker.RUN_OUTPUTS_ROOT / (
            f"{profile.profile_id}_{scenario}_seed{initial_seed}_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        )
        baseline_rates = dict(BASE_PASSENGER_RATES_PER_MIN)
        passenger_rates = dict(effective["passenger_demand"]["rates_per_min"])
        config = demand_mod.ContinuousDemandConfig(
            enabled=True,
            seed=int(demand_seed),
            rates_per_min=passenger_rates,
            profile=demand_mod.effective_passenger_profile(base_route_scenario, "flat"),
            respect_service_cutoffs=False,
        )
        pax_xml, gen_meta = demand_mod.generate_continuous_passenger_route_xml(
            profile,
            output_path=run_dir / "passengers_demand.rou.xml",
            config=config,
            simulation_end_s=int(end_s),
            scenario=base_route_scenario,
            bus_routes_xml=worker.bus_routes_path_for_scenario(base_route_scenario),
        )
        car_route_xml = None
        car_generation = None
        car_seed = None
        if scenario == "HIGH_CAR_DEMAND":
            car_demand_mod = load_viewer_module("fullday_demand")
            car_seed = secrets.randbelow(2_147_483_648)
            car_generation = car_demand_mod.generate_incremental_car_demand_from_baseline(
                worker.PREVIEW_INPUTS_DIR / "routes_F3_fullday.rou.xml",
                run_dir / "car_demand_additions.rou.xml",
                increase_percent=increase_percent,
                seed=int(car_seed),
            )
            car_route_xml = car_generation["output_file"]
            if int(car_generation["baseline_vehicle_count"]) != int(effective["car_demand"]["baseline_vehicle_count"]):
                raise ValueError("F3 baseline car route count changed during scenario preparation")
            effective["car_demand"].update(car_generation)
        if shared is not None:
            shared["passenger_demand"] = gen_meta
            shared["effective_profile"] = config.profile
            shared["rates_per_min"] = dict(config.rates_per_min)
            shared["baseline_rates_per_min"] = baseline_rates
            shared["scenario_generation"] = {
                "passenger_seed": int(demand_seed),
                "car_seed": car_seed,
                "car_demand": car_generation,
            }
            effective["passenger_demand"].update({
                "seed": int(demand_seed),
                "demand_start_s": float(getattr(config, "demand_start_s", 0.0)),
                "demand_end_s": (
                    int(end_s) if getattr(config, "demand_end_s", None) is None
                    else float(config.demand_end_s)
                ),
                "respect_service_cutoffs": bool(config.respect_service_cutoffs),
                "generated_passenger_count": gen_meta.get("total_passengers"),
            })
            effective["configuration_fingerprint"] = build_scenario_configuration(
                scenario, increase_percent, profile_id=profile.profile_id, end_s=int(end_s)
            )["configuration_fingerprint"]
            shared["effective_run_configuration"] = effective
            shared["scenario_config"] = {"scenario_id": scenario, "increase_percent": increase_percent}
            shared["run_directory"] = str(run_dir)
        speed_label = speed_provider() if speed_provider else "2x"
        return worker.SumoLiveController(
            profile_id=profile.profile_id,
            scenario=base_route_scenario,
            seed=int(initial_seed),
            end_s=int(end_s),
            speed_label=speed_label,
            run_dir=run_dir,
            enable_passengers=True,
            passenger_route_xml=pax_xml,
            car_demand_route_xml=car_route_xml,
        )

    return factory
