"""Deterministic monthly USD cost estimates for AWS resources.

All dollar amounts in WasteLens come from this module (never from the LLM).
Rates reflect baseline us-east-1 on-demand pricing.
"""

HOURS_PER_MONTH = 730

EBS_GB_MONTHLY_USD: dict[str, float] = {
    "gp3": 0.08,
    "gp2": 0.10,
    "io1": 0.125,
    "io2": 0.125,
    "st1": 0.045,
    "sc1": 0.015,
    "standard": 0.05,
}
DEFAULT_EBS_GB_MONTHLY_USD = 0.08

UNASSOCIATED_EIP_MONTHLY_USD = round(0.005 * HOURS_PER_MONTH, 2)  # $3.65/month
SNAPSHOT_GB_MONTHLY_USD = 0.05

# Application/Network Load Balancer fixed hourly baseline (us-east-1).
ELB_HOURLY_USD: dict[str, float] = {
    "application": 0.0225,
    "network": 0.0225,
    "gateway": 0.0125,
}
DEFAULT_ELB_HOURLY_USD = 0.0225

# On-demand Linux hourly prices (us-east-1 baseline).
EC2_HOURLY_USD: dict[str, float] = {
    "t3.nano": 0.0052,
    "t3.micro": 0.0104,
    "t3.small": 0.0208,
    "t3.medium": 0.0416,
    "t3.large": 0.0832,
    "t2.nano": 0.0058,
    "t2.micro": 0.0116,
    "t2.small": 0.023,
    "t2.medium": 0.0464,
    "t4g.nano": 0.0042,
    "t4g.micro": 0.0084,
    "m5.large": 0.096,
    "m5.xlarge": 0.192,
    "c5.large": 0.085,
    "r5.large": 0.126,
}
DEFAULT_EC2_HOURLY_USD = 0.0416

# Single-AZ RDS MySQL/Postgres hourly prices (us-east-1 baseline).
RDS_HOURLY_USD: dict[str, float] = {
    "db.t3.micro": 0.017,
    "db.t3.small": 0.034,
    "db.t3.medium": 0.068,
    "db.t3.large": 0.136,
    "db.t4g.micro": 0.016,
    "db.t4g.medium": 0.065,
    "db.m5.large": 0.171,
    "db.m5.xlarge": 0.342,
    "db.r5.large": 0.24,
}
DEFAULT_RDS_HOURLY_USD = 0.068


def ebs_monthly_cost(size_gb: int, volume_type: str = "gp3") -> float:
    """Estimate monthly USD cost for an EBS volume."""
    rate = EBS_GB_MONTHLY_USD.get(volume_type, DEFAULT_EBS_GB_MONTHLY_USD)
    return round(size_gb * rate, 2)


def eip_monthly_cost() -> float:
    """Estimate monthly USD cost for an unassociated Elastic IP."""
    return UNASSOCIATED_EIP_MONTHLY_USD


def snapshot_monthly_cost(volume_size_gb: int) -> float:
    """Estimate monthly USD cost for an EBS snapshot."""
    return round(volume_size_gb * SNAPSHOT_GB_MONTHLY_USD, 2)


def ec2_monthly_cost(instance_type: str) -> float:
    """Estimate monthly USD cost for a continuously running EC2 instance."""
    hourly = EC2_HOURLY_USD.get(instance_type, DEFAULT_EC2_HOURLY_USD)
    return round(hourly * HOURS_PER_MONTH, 2)


def elb_monthly_cost(lb_type: str = "application") -> float:
    """Estimate base monthly USD cost for an idle ALB/NLB."""
    hourly = ELB_HOURLY_USD.get(lb_type, DEFAULT_ELB_HOURLY_USD)
    return round(hourly * HOURS_PER_MONTH, 2)


def rds_monthly_cost(instance_class: str, multi_az: bool = False) -> float:
    """Estimate monthly USD cost for an RDS DB instance."""
    hourly = RDS_HOURLY_USD.get(instance_class, DEFAULT_RDS_HOURLY_USD)
    multiplier = 2.0 if multi_az else 1.0
    return round(hourly * HOURS_PER_MONTH * multiplier, 2)
