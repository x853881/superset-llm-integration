"""Putting back comments the model dropped when it changed a query."""

from waxwing.nltosqlandback.sql_comments import restore

ORIGINAL = """-- Payments out by method, this year
select method,
       count(*) as payments,   -- one row per payment
       sum(amount) total
from finance.payments_out
where paid_on >= date '2026-01-01'  -- this year
  and method <> 'CHEQUE' /* cheques go through a different ledger */
group by method"""


def _without_comments(sql: str) -> str:
    return (sql.replace("-- Payments out by method, this year\n", "")
            .replace("   -- one row per payment", "")
            .replace("  -- this year", "")
            .replace(" /* cheques go through a different ledger */", ""))


def test_dropped_comments_go_back_where_they_were():
    refined = _without_comments(ORIGINAL) + "\nhaving sum(amount) > 10000"
    result = restore(ORIGINAL, refined, "oracle")
    assert result.sql == ORIGINAL + "\nhaving sum(amount) > 10000"
    assert (result.restored, result.lost) == (4, 0)


def test_kept_comments_leave_the_query_as_the_model_wrote_it():
    assert restore(ORIGINAL, ORIGINAL, "oracle").sql == ORIGINAL


def test_a_reworded_header_isnt_doubled_and_a_changed_line_keeps_its_comment_dropped():
    updated = ORIGINAL.replace("-- Payments out by method, this year", "-- Payments out by method and month") \
        .replace("where paid_on >= date '2026-01-01'  -- this year", "where paid_on >= date '2025-01-01'")
    result = restore(ORIGINAL, updated, "oracle")
    assert result.sql == updated
    assert (result.restored, result.lost) == (0, 2)


def test_a_comment_whose_line_appears_twice_isnt_guessed_at():
    original = "select a from (\n  select a from t\n) -- inner\nunion all\nselect a from (\n  select a from u\n)"
    rewritten = original.replace(" -- inner", "")
    assert restore(original, rewritten, "postgres").sql == rewritten


def test_dashes_in_a_string_arent_a_comment():
    original = "select '--x' as a -- the real one\nfrom t"
    result = restore(original, "select '--x' as a\nfrom t where b = 1", "postgres")
    assert result.sql == "select '--x' as a -- the real one\nfrom t where b = 1"
