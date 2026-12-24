from wpmcp.markup import replace_spans, skeleton, spans

FOOTER = ('<!-- wp:paragraph --><p>Open <strong>daily</strong> &amp; late. <a href="/services/" title="All of them">Services</a></p>'
          '<!-- /wp:paragraph --><!-- wp:navigation-link {"label":"Home","url":"/home/"} /--><img src="a.jpg" alt="A chair">')


def test_spans_find_text_attributes_and_block_labels():
    assert [s.text for s in spans(FOOTER)] == ["Open", "daily", "& late.", "All of them", "Services", "Home", "A chair"]


def test_replacing_nothing_is_byte_identical():
    assert replace_spans(FOOTER, {}) == FOOTER


def test_replacements_are_escaped_for_their_context():
    out = replace_spans(FOOTER, {2: "& <late>", 3: 'Say "hi"', 5: 'Le "début" --> fin'})
    assert "&amp; &lt;late&gt;" in out
    assert 'title="Say &quot;hi&quot;"' in out
    assert out.count("-->") == FOOTER.count("-->")  # a label can't close the block comment
    assert spans(out)[5].text == 'Le "début" --> fin'
    assert skeleton(out) == skeleton(FOOTER)


def test_scripts_and_numbers_are_not_translatable():
    assert spans("<script>var a = 'text';</script><style>.b{}</style><p>123 - 45</p>") == []


def test_skeleton_sees_changed_links_and_tags():
    a = '<p>Hi <a href="/x">there</a></p>'
    assert skeleton(a) == skeleton('<p>Salut <a href="/x">toi</a></p>')
    assert skeleton(a) != skeleton('<p>Salut <a href="/evil">toi</a></p>')
    assert skeleton(a) != skeleton("<p>Salut toi</p>")
