import unittest

from tools.fetch_bases import parse


class CardTests(unittest.TestCase):
    def setUp(self):
        self.code = "Metadata/Items/Example"
        self.header = "Hits have (10-15)% chance to refresh Bleeding Duration"
        self.page = """
        <div class="value">Metadata/Items/Example</div>
        <h5 class="card-header"><span class="item_magic">Unrelated</span></h5>
        <h5 class="card-header"><span class='item_magic'>Hits have
        <span class='mod-value'>(10<span class="ndash">—</span>15)</span>% chance to refresh Bleeding Duration</span></h5>
        <table class='table'><tr><th>Family<td>RefreshBleedOnHitChanceLocal<tr><th>Stats<td>
        <li>local refresh bleeding duration on hit % chance <span class="badge bg-primary">10
        <span class="ndash">—</span> 15</span> <span class="badge bg-secondary">Local</span></li></table>"""

    def test_exact_card(self):
        mod, = parse(self.page, self.code, self.header)
        self.assertEqual(mod["text"], self.header)
        self.assertEqual(mod["stats"],[{"name":"local refresh bleeding duration on hit % chance",
                                         "scope":"Local","value":"10 - 15"}])

    def test_mismatch_and_changed_markup(self):
        self.assertEqual(parse(self.page,self.code+"2",self.header),[])
        self.assertEqual(parse(self.page,self.code,self.header.replace("15","25")),[])
        self.assertEqual(parse(self.page.replace("bg-primary","new-css"),self.code,self.header),[])
        self.assertEqual(parse(self.page.replace(">Local<",">Unknown<"),self.code,self.header),[])
