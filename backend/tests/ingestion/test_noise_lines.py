"""Running headers that are not at the page edge must not become headings or chunk text."""

import pytest

from app.ingestion.chunking.cleaner import is_noise_line


@pytest.mark.parametrize("line", [
    "THE GAZETTE OF INDIA EXTRAORDINARY",
    "[Part II—",
    "Sec. 1]",
    "Sec. 1] THE GAZETTE OF INDIA EXTRAORDINARY 87",
    "68 THE GAZETTE OF INDIA EXTRAORDINARY [Part II—",
    "14 THE GAZETTE OF INDIA EXTRAORDINARY [Part II— ",
    "_____________________________________________________________",
    "11/29/26, 4:56 PM Negotiable Instruments Act | Department of District Session Judge",
    "https://session.delhi.gov.in/session/negotiable-instruments-act 14/18",
])
def test_noise_lines_detected(line):
    assert is_noise_line(line)


@pytest.mark.parametrize("line", [
    "318. (1) Whoever, by deceiving any person, fraudulently or dishonestly induces the",
    "(4) Whoever cheats and thereby dishonestly induces the person deceived to deliver",
    "published in the Gazette of India shall be conclusive proof",
    "Section 1. Short title and commencement.",
    "PART II",
    "the period of 30 days referred to in section 7 shall apply",
    "",
])
def test_legal_text_kept(line):
    assert not is_noise_line(line)


@pytest.mark.parametrize("line", [
    "                   Sec. 1]              THE GAZETTE OF INDIA EXTRAORDINARY                       3                " + "_" * 300,
    "                2                 THE GAZETTE OF INDIA EXTRAORDINARY                    [Part II—                " + "_" * 300,
    " Sec. 1]              THE GAZETTE OF INDIA EXTRAORDINARY                       5 " + "_" * 300,
])
def test_header_joined_with_rule_detected(line):
    assert is_noise_line(line)
