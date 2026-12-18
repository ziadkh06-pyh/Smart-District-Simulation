"""Mocked tests for live SUMO walking-person snapshot/render behavior."""

from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace

PROJECT_DIR = Path(__file__).resolve().parents[1]
VIEWER_DIR = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from sumo_live_worker import extract_live_snapshot
from sumo_network_renderer import SumoNetworkRenderer


class _Canvas:
    def __init__(self) -> None:
        self.created: list[tuple[str, tuple[float, ...], dict[str, object]]] = []

    def delete(self, *_args) -> None:
        pass

    def tag_raise(self, *_args) -> None:
        pass

    def create_oval(self, *coords, **options) -> int:
        self.created.append(("oval", tuple(coords), dict(options)))
        return len(self.created)


class _Camera:
    scale = 1.0

    @staticmethod
    def world_to_screen(wx: float, wy: float) -> tuple[float, float]:
        return wx + 10.0, wy + 20.0


def _snapshot_with_people(stages: dict[str, int], positions: dict[str, tuple[float, float]]):
    class _Vehicle:
        @staticmethod
        def getIDList():
            return []

    class _People:
        @staticmethod
        def getIDList():
            return list(stages)

        @staticmethod
        def getStage(person_id: str, stage_index: int):
            assert stage_index == 0
            return SimpleNamespace(stageType=stages[person_id])

        @staticmethod
        def getPosition(person_id: str):
            return positions[person_id]

    conn = SimpleNamespace(vehicle=_Vehicle(), person=_People())
    return extract_live_snapshot(1.0, conn, SimpleNamespace(fsm_state="NORMAL"))


def test_snapshot_includes_only_real_currently_walking_persons_with_converted_positions() -> None:
    snap = _snapshot_with_people(
        {"walker-real-id": 2, "access-pedestrian": 4, "waiting-passenger": 1, "riding-passenger": 3},
        {
            "walker-real-id": (125.0, 45.0),
            "access-pedestrian": (200.0, 55.0),
            "waiting-passenger": (300.0, 60.0),
            "riding-passenger": (500.0, 70.0),
        },
    )
    assert [(p.person_id, p.wx, p.wy) for p in snap.walking_persons] == [
        ("walker-real-id", 125.0, -45.0),
        ("access-pedestrian", 200.0, -55.0),
    ]


def test_missing_or_empty_person_data_produces_no_walking_persons() -> None:
    snap = _snapshot_with_people({}, {})
    assert snap.walking_persons == ()


def _renderer(canvas: _Canvas) -> SumoNetworkRenderer:
    renderer = SumoNetworkRenderer.__new__(SumoNetworkRenderer)
    renderer.canvas = canvas
    renderer.camera = _Camera()
    renderer.network = SimpleNamespace(junction_by_id={}, tls_links={})
    renderer._dynamic_canvas_items = {}
    renderer._dynamic_group_order = []
    renderer._dynamic_group_tags = {}
    renderer._next_dynamic_tag_id = 0
    renderer._dynamic_label_rects = []
    return renderer


def test_renderer_draws_snapshot_positions_and_real_person_id_tags_only() -> None:
    canvas = _Canvas()
    renderer = _renderer(canvas)
    snap = _snapshot_with_people(
        {"real-walker": 2, "waiting-at-stop": 1},
        {"real-walker": (31.0, 42.0), "waiting-at-stop": (400.0, 500.0)},
    )
    renderer.render_dynamic_frame(snap)
    pedestrian_items = [item for item in canvas.created if "pedestrian" in item[2].get("tags", ())]
    assert pedestrian_items
    assert all("person:real-walker" in item[2]["tags"] for item in pedestrian_items)
    # SUMO (31, 42) becomes world (31, -42), then screen center (41, -22).
    x1, y1, x2, y2 = pedestrian_items[0][1]
    assert ((x1 + x2) / 2, (y1 + y2) / 2) == (41.0, -22.0)


def test_renderer_draws_no_pedestrians_when_snapshot_has_no_real_walking_persons() -> None:
    canvas = _Canvas()
    renderer = _renderer(canvas)
    snap = _snapshot_with_people({"waiting-at-stop": 1, "on-bus": 3}, {})
    renderer.render_dynamic_frame(snap)
    assert not [item for item in canvas.created if "pedestrian" in item[2].get("tags", ())]
