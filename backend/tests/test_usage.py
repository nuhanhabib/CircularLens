from datetime import UTC, datetime
from decimal import Decimal

from app.core.config import get_settings
from app.services.usage import TokenUsage, estimate_cost, next_reset, usage_day


def test_cost_uses_the_configured_prices() -> None:
    settings = get_settings()
    usage = TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000, embedding_tokens=2_000_000)

    expected = (
        settings.answer_input_price_per_mtok
        + settings.answer_output_price_per_mtok
        + 2 * settings.embedding_price_per_mtok
    )
    assert estimate_cost(settings, usage) == expected.quantize(Decimal("0.000001"))


def test_days_follow_the_configured_time_zone() -> None:
    settings = get_settings()  # Asia/Dhaka, UTC+6
    late_evening_utc = datetime(2026, 12, 21, 18, 30, tzinfo=UTC)

    assert usage_day(settings, late_evening_utc).isoformat() == "2026-12-22"
    reset = next_reset(settings, late_evening_utc)
    assert reset.astimezone(UTC) == datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
