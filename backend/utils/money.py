from decimal import Decimal, ROUND_HALF_UP

TWO = Decimal("0.01")


def D(v):
    if isinstance(v, Decimal):
        return v
    if v is None or v == "":
        return Decimal("0")
    return Decimal(str(v))


def q2(v):
    return D(v).quantize(TWO, rounding=ROUND_HALF_UP)


def paise(v):
    return int((q2(v) * 100).to_integral_value())
