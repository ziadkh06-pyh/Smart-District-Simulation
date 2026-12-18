"""Authoritative network profile definitions for the V5 2D SUMO Viewer.

Preserves accepted baselines as separate profiles and keeps the isolated
R14 S-curve variant explicitly labeled as Isolated / Unpromoted.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

VIEWER_DIR = Path(__file__).resolve().parent
V5_ROOT = VIEWER_DIR.parent
PREVIEW_INPUTS_DIR = V5_ROOT / "v5_visual_preview" / "inputs"
J2_PROTO_DIR = V5_ROOT / "v5_b1_2_j2_prototype"
R14_VARIANT_DIR = V5_ROOT / "v5_r14_scurve_j2_variant"
PILOT_DIR = V5_ROOT / "v5_b1_pilot"

DEFAULT_PROFILE_ID = "j2_accepted_v5"


@dataclass(frozen=True)
class NetworkProfile:
    profile_id: str
    label: str
    is_default: bool
    is_isolated: bool
    net_xml: Path
    stops_xml: Path
    expected_net_sha256: str
    expected_stops_sha256: str
    enable_j2: bool
    enable_j5_j10: bool
    enable_j14: bool
    tls_ids: tuple[str, ...]
    det_j2_app_pos: str | None = None
    det_j2_app_end_pos: str | None = None


NETWORK_PROFILES: dict[str, NetworkProfile] = {
    "j2_accepted_v5": NetworkProfile(
        profile_id="j2_accepted_v5",
        label="V5-B1.6 Accepted (J2 + Adaptive J5/J10 + J14)",
        is_default=True,
        is_isolated=False,
        net_xml=J2_PROTO_DIR / "smart_district_j2_proto.net.xml",
        stops_xml=PREVIEW_INPUTS_DIR / "busStops.add.xml",
        expected_net_sha256="f67d2870988a9f985ac61af7857316df2ba514dc1b68bc17b2f35a850d323049",
        expected_stops_sha256="21536777fa2b94f813759a22b6ceeca66c03284345bde8acdaa59cad3ce4ce0a",
        enable_j2=True,
        enable_j5_j10=True,
        enable_j14=True,
        tls_ids=("J2", "J3", "J5", "J6", "J9", "J10", "J14"),
        det_j2_app_pos="387.40",
        det_j2_app_end_pos="432.40",
    ),
    "e3_e4j_baseline": NetworkProfile(
        profile_id="e3_e4j_baseline",
        label="E3/E4-J Accepted Baseline (Fixed-Time + J14)",
        is_default=False,
        is_isolated=False,
        net_xml=PREVIEW_INPUTS_DIR / "smart_district_e4j.net.xml",
        stops_xml=PREVIEW_INPUTS_DIR / "busStops.add.xml",
        expected_net_sha256="ac50bfdcde06aa296a83dabca3c219237fff810354ef053a478a45dc9cd8067f",
        expected_stops_sha256="21536777fa2b94f813759a22b6ceeca66c03284345bde8acdaa59cad3ce4ce0a",
        enable_j2=False,
        enable_j5_j10=False,
        enable_j14=True,
        tls_ids=("J3", "J5", "J6", "J9", "J10", "J14"),
    ),
    "j2_r14_scurve_isolated": NetworkProfile(
        profile_id="j2_r14_scurve_isolated",
        label="Isolated / Unpromoted — J2 + R14 S-Curve",
        is_default=False,
        is_isolated=True,
        net_xml=R14_VARIANT_DIR / "smart_district_j2_r14_scurve.net.xml",
        stops_xml=R14_VARIANT_DIR / "busStops_j2_r14.add.xml",
        expected_net_sha256="9ac10f14c4a34f5aac2053caf1365b36432f8a2feed30464d9520ed237bd2d66",
        expected_stops_sha256="294f6c2a06641ba6f795882807ffef008d5b934c8de8c305d5e4ef2df1facfa7",
        enable_j2=True,
        enable_j5_j10=True,
        enable_j14=True,
        tls_ids=("J2", "J3", "J5", "J6", "J9", "J10", "J14"),
        det_j2_app_pos="391.51",
        det_j2_app_end_pos="436.51",
    ),
}


def get_network_profile(profile_id: str = DEFAULT_PROFILE_ID) -> NetworkProfile:
    if profile_id not in NETWORK_PROFILES:
        raise ValueError(f"Unknown network profile {profile_id!r}; expected one of {tuple(NETWORK_PROFILES)}")
    return NETWORK_PROFILES[profile_id]


def verify_profile_hashes(profile: NetworkProfile) -> dict[str, object]:
    net_sha = hashlib.sha256(profile.net_xml.read_bytes()).hexdigest()
    stops_sha = hashlib.sha256(profile.stops_xml.read_bytes()).hexdigest()
    return {
        "profile_id": profile.profile_id,
        "net_match": net_sha == profile.expected_net_sha256,
        "stops_match": stops_sha == profile.expected_stops_sha256,
        "net_sha256": net_sha,
        "stops_sha256": stops_sha,
    }
