from services.system.health import HealthService, HealthState


def test_check_reports_ok_with_name_and_version() -> None:
    report = HealthService(name="harness", version="1.2.3").check()

    assert (report.name, report.version, report.state) == ("harness", "1.2.3", HealthState.OK)
