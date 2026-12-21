"""Shared helpers for WasteLens resource detectors."""

IGNORE_TAG_KEY = "wastelens:ignore"


def tags_to_dict(tags: list[dict[str, str]] | None) -> dict[str, str]:
    """Convert AWS Tag list [{'Key': ..., 'Value': ...}] to a flat dict."""
    if not tags:
        return {}
    return {t["Key"]: t.get("Value", "") for t in tags if "Key" in t}


def is_ignored(tags: list[dict[str, str]] | None) -> bool:
    """Return True when a resource is opted out via wastelens:ignore=true."""
    tag_map = tags_to_dict(tags)
    return tag_map.get(IGNORE_TAG_KEY, "").lower() == "true"


def get_region(client) -> str:
    """Extract AWS region name from a boto3 client."""
    return getattr(client.meta, "region_name", None) or "unknown"
