"""Lambda handler: runs a single WasteLens detector."""
from src.detectors import DETECTORS


def handler(event: dict, context=None) -> dict:
    """Run the requested detector from event['detector'] and return findings."""
    detector_name = event.get("detector")
    if detector_name not in DETECTORS:
        raise ValueError(f"Unknown detector: {detector_name!r}")

    findings = DETECTORS[detector_name]()
    return {
        "detector": detector_name,
        "findings": findings,
    }
