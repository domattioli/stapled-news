from stapled.analyze.aspects import assign_aspect


def test_aspect_assignment_is_closed_and_deterministic():
    assert assign_aspect("Court files lawsuit against agency").aspect == "legal_action"
    assert assign_aspect("Court files lawsuit against agency") == assign_aspect(
        "Court files lawsuit against agency"
    )


def test_multi_aspect_and_unrecognized_headlines_abstain():
    result = assign_aspect("President announces plan and appoints minister")
    assert (result.aspect, result.reason) == ("unknown_aspect", "multi_aspect")
    assert assign_aspect("A curious development unfolds").reason == "unsupported_aspect"


def test_punctuation_next_to_a_trigger_word_does_not_hide_it():
    assert assign_aspect("Democratic socialist wins; governor bid ends").aspect == "occurrence"
    # "wins," was invisible, so this looked like a single-aspect statement.
    assert assign_aspect("After midterm wins, executive says he is progressive").reason == "multi_aspect"
    # Compounds and possessives stay whole words: neither is the trigger "plan" or "dead".
    assert assign_aspect("The plan's critics gather").reason == "unsupported_aspect"
    assert assign_aspect("Brain-dead policy debate continues").reason == "unsupported_aspect"
