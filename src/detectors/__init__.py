"""Registry of WasteLens resource detectors."""
from src.detectors.ebs import find_unattached_volumes
from src.detectors.ec2_idle import find_idle_instances
from src.detectors.eip import find_unassociated_eips
from src.detectors.elb_idle import find_idle_load_balancers
from src.detectors.rds_idle import find_idle_rds_instances
from src.detectors.snapshots import find_old_snapshots

DETECTORS = {
    "ebs_unattached": find_unattached_volumes,
    "eip_unassociated": find_unassociated_eips,
    "snapshot_orphaned": find_old_snapshots,
    "ec2_idle": find_idle_instances,
    "elb_idle": find_idle_load_balancers,
    "rds_idle": find_idle_rds_instances,
}

ALL_DETECTORS = list(DETECTORS.keys())

__all__ = [
    "ALL_DETECTORS",
    "DETECTORS",
    "find_idle_instances",
    "find_idle_load_balancers",
    "find_idle_rds_instances",
    "find_old_snapshots",
    "find_unassociated_eips",
    "find_unattached_volumes",
]
