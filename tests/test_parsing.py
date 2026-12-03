"""Unit tests for the parsers / normalizers (STT-messy input handling)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app import parsing  # noqa: E402


def test_property_types():
    assert parsing.normalize_property_type("it's a flat") == "residential"
    assert parsing.normalize_property_type("shop hai") == "commercial"
    assert parsing.normalize_property_type("factory") == "industrial"
    assert parsing.normalize_property_type("kheti ki zameen") == "agricultural"


def test_documents_negation_beats_positive():
    assert parsing.normalize_documents("no originals with me") == "not_available"
    assert parsing.normalize_documents("documents are ready") == "originals_ready"
    assert parsing.normalize_documents("papers are with the bank") == "pledged_with_bank"


def test_amount_parsing():
    assert parsing.parse_amount("75 lakh") == 7_500_000
    assert parsing.parse_amount("1 crore") == 10_000_000
    assert parsing.parse_amount("50L") == 5_000_000
    assert parsing.parse_amount("7500000") == 7_500_000
    assert parsing.parse_amount("60 lakhs") == 6_000_000


def test_income_modes():
    assert parsing.normalize_income_mode("comes to my bank account") == "bank"
    assert parsing.normalize_income_mode("cash only") == "cash"
    assert parsing.normalize_income_mode("kuch cash kuch bank") == "mixed"
    assert parsing.normalize_income_mode("I have no bank account, cash only") == "cash"


def test_transfer_detection_and_closed_loan():
    assert parsing.detect_transfer("I already have a loan on this property") is True
    assert parsing.detect_transfer("want to reduce my EMI") is True
    assert parsing.detect_transfer("had a loan but it's closed now") is False


def test_transfer_negation_is_not_a_transfer():
    assert parsing.detect_transfer("I don't have a home loan") is False
    assert parsing.detect_transfer("I don't have any existing loan") is False
    assert parsing.detect_transfer("I have no mortgage") is False
    assert parsing.detect_transfer("I have a home loan") is True
    assert parsing.detect_transfer("no loan but I want to reduce my EMI") is True
    # "no mortgage" must not be logged as documents pledged either
    assert parsing.normalize_documents("I have no mortgage") is None


def test_tenure_parsing():
    assert parsing.parse_tenure("10 years") == 10
    assert parsing.parse_tenure("3 saal") == 3
    assert parsing.parse_tenure("15") == 15


def test_tenure_does_not_grab_the_amount():
    assert parsing.parse_tenure("I need 60 lakh for 10 years") == 10
    assert parsing.parse_tenure("50 lakh, repay over 12 saal") == 12
    assert parsing.parse_tenure("tenure of 8 years, amount 1 crore") == 8


def test_amount_prefers_unit_bearing_number():
    assert parsing.parse_amount("I need 60 lakh for 10 years") == 6_000_000
    assert parsing.parse_amount("10 years at 60 lakh") == 6_000_000


def test_ownership_and_documents_variants():
    assert parsing.normalize_ownership("property is in my name and my wife's name") == "joint"
    assert parsing.normalize_ownership("sole owner") == "sole"
    assert parsing.normalize_documents("I have all the documents") == "originals_ready"
