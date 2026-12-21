from ayase_quart.search.providers.lnx import (
    PREFIX_ONLY_FUZZY_CONFIG,
    get_text_queries,
    sanitize_filter_value,
    sanitize_free_text,
    scope_free_text_to_field,
)


def test_sanitize_free_text():
    # lnx converts this to deg
    assert sanitize_free_text('°') == '°'

    assert sanitize_free_text("don't") == "don't"

    assert sanitize_free_text('sun and sky') == 'sun and sky'

    assert sanitize_free_text('foo(bar)') == 'foo bar'
    assert sanitize_free_text('3:30') == '3 30'
    assert sanitize_free_text('^a^b^') == 'a b'
    assert sanitize_free_text('{a}[b]') == 'a b'
    assert sanitize_free_text('{phg}') == 'phg'
    assert sanitize_free_text('a`b[]()') == 'a b'

    assert sanitize_free_text('"exact phrase"') == '"exact phrase"'
    assert sanitize_free_text('foo "bar baz"') == 'foo "bar baz"'
    assert sanitize_free_text('"search ""engine"') == '"search ""engine"'

    assert sanitize_free_text('he "llo') == 'he llo'
    assert sanitize_free_text('"unclosed') == 'unclosed'
    assert sanitize_free_text('""') == ''

    assert sanitize_free_text('>70') == '70'
    assert sanitize_free_text('>=5') == '=5'
    assert sanitize_free_text('<5') == '5'
    assert sanitize_free_text('<=10') == '=10'

    assert sanitize_free_text('a >b') == 'a b'
    assert sanitize_free_text('a<b') == 'a<b'

    assert sanitize_free_text('-z ') == 'z' # leading - errors for alpha
    assert sanitize_free_text('-66 ') == '66' # leading - ok for int
    assert sanitize_free_text('+35') == '+35'
    assert sanitize_free_text('-66+80') == '66+80'
    assert sanitize_free_text('-66 -80') == '66 -80'
    assert sanitize_free_text('-66 +80 ') == '66 +80'

    assert sanitize_free_text('e-mail') == 'e-mail'
    assert sanitize_free_text('+devices +usb-c +e-waste -adapter') == '+devices +usb-c +e-waste -adapter'

    # we'll just strip the symbols here
    assert sanitize_free_text(' ++35') == '35'
    assert sanitize_free_text('-+-+66') == '66'
    assert sanitize_free_text('--66+80') == '66+80' # could be unintentionally inversed, but oh well

    assert sanitize_free_text('c++') == 'c++'
    assert sanitize_free_text('c+-') == 'c+-'
    assert sanitize_free_text('c--') == 'c--'


    assert sanitize_free_text('- ') == ''
    assert sanitize_free_text(' +') == ''
    assert sanitize_free_text('+') == ''

    assert sanitize_free_text('*35') == '*35'

    # NOT results in nothing, but it's not an LNX error response, so we don't strip it
    assert sanitize_free_text('a AND b OR NOT c') == 'a AND b OR NOT c'

    assert sanitize_free_text('...') == '...'
    assert sanitize_free_text('a.b,c;d~e') == 'a.b,c;d~e'

    assert sanitize_free_text('::') == ''
    assert sanitize_free_text(':()[]:') == ''

    assert sanitize_free_text(':()[]:z') == 'z'

    assert sanitize_free_text('') == ''

    # lnx/deunicode will handle this
    # https://github.com/kornelski/deunicode/#examples
    assert sanitize_free_text('🎃☣ emoji') == '🎃☣ emoji'
    assert sanitize_free_text('étude') == 'étude'
    assert sanitize_free_text('37°C') == '37°C'


def test_sanitize_free_text_quotes_signs_and_wildcards():
    assert sanitize_free_text('"unclosed + foo(bar) 100% sk*ate [baz]') == 'unclosed + foo bar 100% sk*ate baz'
    assert sanitize_free_text("''unclosed' +foo ++bar 50%_done? \"*? ~^") == "''unclosed' +foo bar 50%_done? *? ~"
    assert sanitize_free_text('+++"foo bar" baz(qux) 90% *x* {phg}:tag') == '"foo bar" baz qux 90% *x* phg tag'
    assert sanitize_free_text('"don\'t" +"lazy dog" -"bad cat" 100%_done*') == '"don\'t" +"lazy dog" -"bad cat" 100%_done*'
    assert sanitize_free_text('+++foo "bar baz 100% sk*ate?') == 'foo bar baz 100% sk*ate?'
    assert sanitize_free_text("  +'quoted' ++ --- -x y% z* ^`{}()[]:") == "+'quoted' -x y% z*"
    assert sanitize_free_text('sun and sky foo(bar) >70 {a}[b] ^a^b^ 3:30 a.b,c;d~e ... :: {phg} 100%_done?') == 'sun and sky foo bar 70 a b a b 3 30 a.b,c;d~e ... phg 100%_done?'
    assert sanitize_free_text('"search ""engine" a.b,c;d~e ... :: {phg} 100%_done?') == '"search ""engine" a.b,c;d~e ... phg 100%_done?'
    assert sanitize_free_text('title:skate comment:foo title:"unclosed comment:{bar}') == 'title skate comment foo title unclosed comment bar'


def test_sanitize_filter_value():
    assert sanitize_filter_value('abc!+/=._-XYZ') == 'abc!+/=._-XYZ'
    assert sanitize_filter_value("a' OR title:secret {phg}") == 'aORtitlesecretphg'
    assert sanitize_filter_value('!abc" OR num:1') == '!abcORnum1'
    assert sanitize_filter_value('+-abc') == 'abc'
    assert sanitize_filter_value('"():{}[] ') == ''


def test_scope_free_text_to_field():
    assert scope_free_text_to_field('title', 'skate') == 'title:skate'
    assert scope_free_text_to_field('comment', 'skate') == 'comment:skate'
    assert scope_free_text_to_field('title', 'foo bar') == 'title:foo title:bar'
    assert scope_free_text_to_field('title', 'foo  bar') == 'title:foo title:bar'

    assert scope_free_text_to_field('title', '"exact phrase"') == 'title:"exact phrase"'
    assert scope_free_text_to_field('comment', 'foo "bar baz"') == 'comment:foo comment:"bar baz"'
    assert scope_free_text_to_field('title', '+devices +usb-c -adapter') == '+title:devices +title:usb-c -title:adapter'
    assert scope_free_text_to_field('comment', '+"lazy dog" -"bad cat"') == '+comment:"lazy dog" -comment:"bad cat"'
    assert scope_free_text_to_field('title', 'x AND y OR NOT z') == 'title:x AND title:y OR NOT title:z'

    assert scope_free_text_to_field('title', 'étude') == 'title:étude'
    assert scope_free_text_to_field('title', '') == ''
    assert scope_free_text_to_field('title', 'AND OR NOT') == ''
    assert scope_free_text_to_field('title', '+ -') == ''

    assert scope_free_text_to_field('title', sanitize_free_text('"unclosed + foo(bar) 100% sk*ate [baz]')) == 'title:unclosed title:foo title:bar title:100% title:sk*ate title:baz'
    assert scope_free_text_to_field('comment', sanitize_free_text("''unclosed' +foo ++bar 50%_done? \"*? ~^")) == "comment:''unclosed' +comment:foo comment:bar comment:50%_done? comment:*? comment:~"
    assert scope_free_text_to_field('title', sanitize_free_text('+++"foo bar" baz(qux) 90% *x* {phg}:tag')) == 'title:"foo bar" title:baz title:qux title:90% title:*x* title:phg title:tag'
    assert scope_free_text_to_field('comment', sanitize_free_text("  +'quoted' ++ --- -x y% z* ^`{}()[]:")) == "+comment:'quoted' -comment:x comment:y% comment:z*"
    assert scope_free_text_to_field('title', sanitize_free_text('sun and sky foo(bar) >70 {a}[b] ^a^b^ 3:30 a.b,c;d~e ... :: {phg} 100%_done?')) == 'title:sun title:and title:sky title:foo title:bar title:70 title:a title:b title:a title:b title:3 title:30 title:a.b,c;d~e title:... title:phg title:100%_done?'
    assert scope_free_text_to_field('comment', sanitize_free_text('sun and sky foo(bar) >70 "exact phrase" +foo -bar 100% sk*ate {phg}')) == 'comment:sun comment:and comment:sky comment:foo comment:bar comment:70 comment:"exact phrase" +comment:foo -comment:bar comment:100% comment:sk*ate comment:phg'
    assert scope_free_text_to_field('title', sanitize_free_text('title:skate comment:foo')) == 'title:title title:skate title:comment title:foo'
    assert scope_free_text_to_field('comment', sanitize_free_text('title:skate comment:foo')) == 'comment:title comment:skate comment:comment comment:foo'


def test_get_text_queries():
    assert PREFIX_ONLY_FUZZY_CONFIG == {'min_length_distance1': 1_000_000, 'min_length_distance2': 1_000_000}
    assert get_text_queries(['comment'], 'foo(bar) >70') == [
        {'occur': 'must', 'fuzzy': {'ctx': 'foo', 'fields': ['comment'], **PREFIX_ONLY_FUZZY_CONFIG}},
        {'occur': 'must', 'fuzzy': {'ctx': 'bar', 'fields': ['comment'], **PREFIX_ONLY_FUZZY_CONFIG}},
        {'occur': 'must', 'fuzzy': {'ctx': '70', 'fields': ['comment'], **PREFIX_ONLY_FUZZY_CONFIG}},
    ]
    assert get_text_queries(['title'], 'shoe') == [{'occur': 'must', 'fuzzy': {'ctx': 'shoe', 'fields': ['title'], **PREFIX_ONLY_FUZZY_CONFIG}}]
    assert get_text_queries(['title', 'comment'], 'skate shoe') == [
        {'occur': 'must', 'fuzzy': {'ctx': 'skate', 'fields': ['title', 'comment'], **PREFIX_ONLY_FUZZY_CONFIG}},
        {'occur': 'must', 'fuzzy': {'ctx': 'shoe', 'fields': ['title', 'comment'], **PREFIX_ONLY_FUZZY_CONFIG}},
    ]

    assert get_text_queries(['comment'], '+foo "bar baz" -qux') == [{'occur': 'must', 'normal': {'ctx': '+comment:foo comment:"bar baz" -comment:qux'}}]
    assert get_text_queries(['title'], '"exact phrase"') == [{'occur': 'must', 'normal': {'ctx': 'title:"exact phrase"'}}]
    assert get_text_queries(['title', 'comment'], '+foo "bar baz" -qux') == [{'occur': 'must', 'normal': {'ctx': '(+title:foo title:"bar baz" -title:qux) OR (+comment:foo comment:"bar baz" -comment:qux)'}}]

    assert get_text_queries(['comment'], '::') == []
    assert get_text_queries(['comment'], '') == []
    assert get_text_queries(['comment'], 'AND OR NOT') == []


if __name__=='__main__':
    test_sanitize_free_text()
    test_get_text_queries()
