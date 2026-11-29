"""Act-aware search: which Acts does a question name?"""

import pytest

from app.rag.act_scope import distinctive_words, match_sources

SOURCES = [(sid, distinctive_words(title)) for sid, title in [
    ("bns", "Bharatiya Nyaya Sanhita, 2023"),
    ("bnss", "Bharatiya Nagarik Suraksha Sanhita, 2023"),
    ("ica", "indian-contract-act"),
    ("ni", "Negotiable Instruments Act, 1881"),
    ("hma", "Hindu Marriage Act, 1955"),
    ("hsa", "Hindu Succession Act, 1956"),
    ("rti", "Right to Information Act, 2005"),
    ("coi", "Constitution of India"),
    ("pocso", "Protection of Children from Sexual Offences Act, 2012"),
]]


@pytest.mark.parametrize("question, expected", [
    ("Under which provisions of the Bharatiya Nyaya Sanhita can he be charged?", ["bns"]),
    ("What are his rights under the Bharatiya Nagarik Suraksha Sanhita?", ["bnss"]),
    ("What are the essentials of a valid contract under the Indian Contract Act?", ["ica"]),
    ("Punishment for dishonour of a cheque under the Negotiable Instruments Act?", ["ni"]),
    ("What is the punishment for cheque bounce?", ["ni"]),
    ("Is the offence bailable under BNS?", ["bns"]),
    ("Arrest procedure under BNSS", ["bnss"]),
    ("Grounds for divorce under the Hindu Marriage Act", ["hma"]),
    ("Reply time for an RTI application", ["rti"]),
    ("What does Article 21 of the Constitution protect?", ["coi"]),
    ("Who must report an offence under POCSO?", ["pocso"]),
    ("Can my landlord evict me without notice?", []),
])
def test_named_acts_are_detected(question, expected):
    assert match_sources(question, SOURCES) == expected


def test_shared_word_alone_does_not_match():
    # "Sanhita" alone names neither BNS nor BNSS.
    assert match_sources("What does the sanhita say about bail?", SOURCES) == []


@pytest.mark.parametrize("question, kept, removed", [
    ("What are the essentials of a valid contract under the Indian Contract Act?", "essentials of a valid contract", "Indian Contract Act"),
    ("Under which provisions of the Bharatiya Nyaya Sanhita is cheating punishable?", "cheating punishable", "Nyaya"),
    ("Is the offence bailable under BNS?", "offence bailable", "BNS"),
])
def test_act_name_removed_for_search_inside_the_act(question, kept, removed):
    from app.rag.act_scope import strip_act_names

    out = strip_act_names(question)
    assert kept in out and removed not in out


def test_too_short_after_stripping_keeps_original():
    from app.rag.act_scope import strip_act_names

    assert strip_act_names("Explain the BNS") == "Explain the BNS"


def test_everyday_words_expanded_to_statute_wording():
    from app.rag.store_retriever import expand_query

    assert "loss" in expand_query("liability of a bailee if the goods are lost")
    assert "dishonour" in expand_query("my cheque bounced")
    assert expand_query("compensation for breach") == "compensation for breach"
