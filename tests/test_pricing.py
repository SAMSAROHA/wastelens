from src.pricing import (
    ebs_monthly_cost,
    ec2_monthly_cost,
    eip_monthly_cost,
    snapshot_monthly_cost,
)


def test_pricing_calculations():
    assert ebs_monthly_cost(100, "gp3") == 8.0
    assert ebs_monthly_cost(100, "gp2") == 10.0
    assert eip_monthly_cost() == 3.65
    assert snapshot_monthly_cost(20) == 1.0
    assert ec2_monthly_cost("t3.nano") == round(0.0052 * 730, 2)
