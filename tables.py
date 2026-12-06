#import django_tables2 as tables


class NumberColumn(tables.Column):
    def render(self, value):
        return '{:,}'.format(value)

class SummingColumn(tables.Column):
    def render(self, value):
        return '{:,}'.format(value)
    def render_footer(self, bound_column, table):
        return '{:,}'.format(sum(bound_column.accessor.resolve(row) for row in table.data))


class PolistTable(tables.Table):
    sea_text = tables.Column()
    style_text = tables.Column()
    customer_text = tables.Column()
    styletype_text = tables.Column()
    planfty_text = tables.Column()
    buy_text= tables.Column(footer="Total:")

    FOB = SummingColumn(attrs={"td": {"class":"text-end"}})
    QTY = SummingColumn(attrs={"td": {"class":"text-end"}})

    class Meta:
        attrs = {'class': 'table table-striped table-sm text-end'}
        # attrs = {"td": {"class":"text-end"}}
        # exclude = ('buy_text',)

class SimstyleTable(tables.Table):
    season_text = tables.Column()
    style_text = tables.Column()
    style_type_text = tables.Column()
    factoryname_text = tables.Column()
    class Meta:
        attrs = {'class': 'paleblue'}

class Prod_histtable(tables.Table):

    group_text = tables.Column()
    mpo_text= tables.Column()
    prod_date = tables.Column()

    QTY = SummingColumn(attrs={"td": {"class":"text-end"},"thead": {"class": "thead-dark"}})
    class Meta:
        attrs = {'class': 'paleblue'}

