"""Real Finance SQL on a disposable, explicitly named loopback PostgreSQL database."""
import os
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.schema import Base
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.models.payment import Payment
from app.models.shop import Shop
from app.models.shop_operation import ShopOperation
from app.services.finance_time import bounds, zone
from app.services.financial_analysis_service import get_financial_overview
from app.services.commercial_details import details
from app.routers.pwa_finance import finance_overview


@pytest.fixture(scope='module')
def engine():
    value = os.getenv('TZ_TEST_DATABASE_URL')
    if not value:
        pytest.skip('TZ_TEST_DATABASE_URL required for disposable PostgreSQL tests')
    url = make_url(value)
    assert url.host in ('127.0.0.1', 'localhost') and url.database == 'whatzabi_timezone_tests'
    engine = create_engine(value)
    with engine.connect() as connection:
        assert connection.execute(text('select current_database()')).scalar_one() == 'whatzabi_timezone_tests'
        assert not inspect(connection).get_table_names(), 'Tests require an empty disposable database'
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection) as session:
            yield session
        transaction.rollback()


def test_additive_migration_is_repeatable_and_does_not_backfill(engine):
    # Reproduce the previous schema with both an unconfigured and a configured shop.
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO merchants(id,whatsapp_number) VALUES(9001,'synthetic-migration')"))
        connection.execute(text("INSERT INTO shops(id,merchant_id,name,code,business_timezone) VALUES(9001,9001,'Unknown','UNKNOWN',NULL),(9002,9001,'Known','KNOWN','Africa/Dakar')"))
        connection.execute(text('ALTER TABLE shops DROP COLUMN country_code'))
    sql = (Path(__file__).parents[1] / 'migrations/006_shop_country.sql').read_text()
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
        for _ in range(2):
            connection.exec_driver_sql(sql)
        assert connection.execute(text('SELECT business_timezone,country_code FROM shops ORDER BY id')).all() == [(None, None), ('Africa/Dakar', None)]
        connection.execute(text('DELETE FROM shops'))
        connection.execute(text('DELETE FROM merchants'))


@pytest.mark.parametrize('country,name', [('BJ','Africa/Porto-Novo'),('SN','Africa/Dakar'),('FR','Europe/Paris')])
@pytest.mark.parametrize('day', [date(2026,1,1), date(2026,3,29), date(2026,10,25), date(2026,12,31)])
def test_finance_sql_boundaries_receipts_margin_and_details(db, country, name, day):
    merchant = Merchant(whatsapp_number='synthetic-finance', shop_name='Finance')
    db.add(merchant); db.flush()
    shop = Shop(merchant_id=merchant.id, name='Test', code='TEST', business_timezone=name, country_code=country)
    other = Shop(merchant_id=merchant.id, name='Other', code='OTHER', business_timezone='Africa/Dakar')
    db.add_all([shop,other]); db.flush()
    db.info.update(merchant_id=merchant.id, pwa_shop_id=shop.id)
    product = Product(merchant_id=merchant.id, name='Synthetic product', unit='piece', price=100, purchase_price=60, stock=0)
    db.add(product); db.flush()
    start,end = bounds(day,day,zone(db,shop.id))
    points = [start-timedelta(microseconds=1), start, end-timedelta(microseconds=1), end]
    for index, instant in enumerate(points):
        sale = Sale(merchant_id=merchant.id, currency_code='XOF', total_amount=100,
            remaining_amount=0, paid_amount=100, status='paid', created_at=instant.replace(tzinfo=None))
        db.add(sale); db.flush()
        db.add_all([
            ShopOperation(merchant_id=merchant.id, shop_id=shop.id, entity_type='sale', entity_id=sale.id),
            SaleItem(sale_id=sale.id, product_id=product.id, quantity=1, unit_price=100, unit_cost_snapshot=60, line_total=100),
            # The effective receipt date is deliberately independent of the sale date.
            Payment(merchant_id=merchant.id, sale_id=sale.id, amount=(index+1)*10, effective_at=points[3-index]),
        ])
    cancelled = Sale(merchant_id=merchant.id, currency_code='XOF', total_amount=999, status='cancelled', created_at=start.replace(tzinfo=None))
    foreign = Sale(merchant_id=merchant.id, currency_code='XOF', total_amount=9999, status='paid', created_at=start.replace(tzinfo=None))
    db.add_all([cancelled,foreign]); db.flush()
    db.add_all([
        ShopOperation(merchant_id=merchant.id, shop_id=shop.id, entity_type='sale', entity_id=cancelled.id),
        ShopOperation(merchant_id=merchant.id, shop_id=other.id, entity_type='sale', entity_id=foreign.id),
        Payment(merchant_id=merchant.id, sale_id=cancelled.id, amount=50, effective_at=start),
        Payment(merchant_id=merchant.id, sale_id=cancelled.id, amount=7, effective_at=None),
    ])
    db.flush()
    period = get_financial_overview(merchant_id=merchant.id, shop_id=shop.id, db=db, since=day, until=day)
    assert (period.sales_total,period.cogs,period.gross_margin) == (200,120,80)
    assert period.sales_paid == 100  # 20 + 30 + 50, including the cancelled sale receipt.
    assert period.unknown_receipts_amount == 7
    assert period.net_cash_flow == 100
    assert period.gross_margin_rate == 40
    assert details(db,'sales',day,day)['known_amount'] == period.sales_total
    receipts = details(db,'receipts',day,day)
    assert receipts['known_amount'] == period.sales_paid
    assert receipts['unknown_amount'] == 7
    http_payload = finance_overview(period='custom', as_of=None, since=day, until=day, db=db, _allowed=None)
    assert http_payload['business_timezone'] == name
    assert http_payload['activity']['sales_total'] == 200
    all_time = get_financial_overview(merchant_id=merchant.id, shop_id=shop.id, db=db)
    assert (all_time.sales_total,all_time.cogs,all_time.gross_margin,all_time.sales_paid) == (400,240,160,150)
    # Changing only the calendar grouping cannot alter lifetime commercial amounts.
    shop.business_timezone = 'Africa/Dakar' if country != 'SN' else 'Europe/Paris'
    db.flush()
    changed = get_financial_overview(merchant_id=merchant.id, shop_id=shop.id, db=db)
    assert changed == all_time
