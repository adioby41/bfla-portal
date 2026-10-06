from datetime import date


def document_valid_on(issued_on: date | None, valid_until: date, on_date: date) -> bool:
    """Действует ли документ на дату старта.

    День окончания включительно: документ «до 15.01.2027» действует 15 января.
    Документ, выданный позже даты старта, на эту дату ещё не действует.
    """
    if issued_on is not None and on_date < issued_on:
        return False
    return on_date <= valid_until


def expires_soon(valid_until: date, today: date, days: int = 30) -> bool:
    """Предупреждение за 30 дней до окончания (антидопинг, лицензия)."""
    return today <= valid_until and (valid_until - today).days <= days
