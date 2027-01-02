from papers import pages


def test_a_page_closed_by_robots_is_not_fetched_and_an_open_one_is():
    r = "User-agent: *\nDisallow: /private/\n"
    assert pages.allowed(r, "https://x.org/a") and not pages.allowed(r, "https://x.org/private/a")
    assert pages.allowed("", "https://x.org/a")


def test_a_table_row_keeps_its_cells_apart_and_scripts_are_left_out():
    t = pages.text_of("<script>var a=1</script><table><tr><td>50</td><td> 52 </td></tr><tr><td>-0.2 (5.71)</td></tr></table>")
    assert t == "50 | 52\n-0.2 (5.71)"
