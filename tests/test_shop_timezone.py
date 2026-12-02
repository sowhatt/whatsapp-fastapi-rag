"""Timezone confirmation and calendar boundaries, with synthetic SQLite data only."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import require_pwa_merchant
from app.db.schema import Base
from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.shop import Shop
from app.models.transaction_event import TransactionEvent
from app.routers import auth, pwa_finance, pwa_settings
from app.services.activation_invitation_service import (
    activation_context, create_activation_invitation, INVITATION_PURPOSE_PILOT_OWNER,
)
from app.services.finance_time import bounds, zone
from app.services.pilot_provisioning_service import create_pending_pilot

ZONES = [('BJ', 'Africa/Porto-Novo'), ('SN', 'Africa/Dakar'), ('FR', 'Europe/Paris')]


@pytest.fixture
def db():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def account(db):
    result = create_pending_pilot(db, whatsapp_number='22997009901', merchant_name='Timezone test', owner_name='Synthetic owner')
    db.commit()
    db.info.update(merchant_id=result.merchant.id, pwa_shop_id=result.shop.id, pwa_role='OWNER')
    return result


@pytest.fixture
def client(db, account):
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(pwa_settings.router, prefix='/pwa')
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_pwa_merchant] = lambda: account.merchant
    with TestClient(app) as client:
        yield client


def choice(shop, country='BJ', name='Africa/Porto-Novo', **extra):
    return dict(shop_id=shop.id, country_code=country, business_timezone=name,
                previous_timezone=shop.business_timezone, previous_country_code=shop.country_code,
                confirmed=True, **extra)


def invitation(db, account):
    result = create_activation_invitation(db, merchant=account.merchant, user=account.user,
        phone_number=account.phone.phone_number, purpose=INVITATION_PURPOSE_PILOT_OWNER)
    db.commit()
    return result


@pytest.mark.parametrize('country,name', ZONES)
def test_activation_confirms_country_and_timezone_atomically(client, db, account, country, name):
    invite = invitation(db, account)
    payload = {'token': invite.token, 'password': 'Synthetic-test-password!',
               'shop_timezones': [choice(account.shop, country, name)]}
    before = client.post('/auth/activation-context', json={'token': invite.token}).json()
    assert before['shops'][0]['business_timezone'] is None
    assert all(name in before['timezones'] for _, name in ZONES)
    response = client.post('/auth/activate', json=payload)
    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.get(Shop, account.shop.id).business_timezone == name
    assert db.get(Shop, account.shop.id).country_code == country
    assert account.user.is_active and invite.invitation.used_at is not None
    assert client.post('/auth/activate', json=payload).status_code == 410
    assert client.post('/auth/activation-context', json={'token': invite.token}).json()['activated'] is True
    assert db.query(TransactionEvent).count() == 1


@pytest.mark.parametrize('mutation', ['missing', 'unconfirmed', 'invalid_zone', 'invalid_country', 'wrong_shop', 'duplicate'])
def test_activation_rejects_incomplete_confirmation(client, db, account, mutation):
    invite = invitation(db, account)
    item = choice(account.shop)
    choices = [item]
    if mutation == 'missing': choices = []
    if mutation == 'unconfirmed': item['confirmed'] = False
    if mutation == 'invalid_zone': item['business_timezone'] = 'Mars/Olympus'
    if mutation == 'invalid_country': item['country_code'] = ''
    if mutation == 'wrong_shop': item['shop_id'] += 100
    if mutation == 'duplicate': choices.append(item)
    response = client.post('/auth/activate', json={'token': invite.token, 'password': 'Synthetic-test-password!', 'shop_timezones': choices})
    assert response.status_code == 422
    db.expire_all()
    assert account.shop.business_timezone is None
    assert account.shop.country_code is None
    assert invite.invitation.used_at is None
    assert account.user.is_active is False
    assert db.query(TransactionEvent).count() == 0


@pytest.mark.parametrize('country,name', ZONES)
def test_existing_shop_persists_once_without_changing_other_shop(client, db, account, country, name):
    other = Shop(merchant_id=account.merchant.id, name='Other', code='OTHER')
    db.add(other); db.commit()
    for _ in range(2):
        assert client.get('/pwa/settings/commerce').json()['business_timezone'] is None
        with pytest.raises(HTTPException) as exc: zone(db, account.shop.id)
        assert exc.value.detail['code'] == 'shop_timezone_required'
    payload = choice(account.shop, country, name)
    for _ in range(2):
        response = client.patch('/pwa/settings/commerce/timezone', json=payload)
        assert response.status_code == 200, response.text
    db.expire_all()
    assert client.get('/pwa/settings/commerce').json()['business_timezone'] == name
    assert zone(db, account.shop.id).key == name
    assert other.business_timezone is None and other.country_code is None
    assert account.merchant.country_code == 'BJ'
    assert db.query(TransactionEvent).count() == 1
    with Session(db.bind) as fresh:
        assert fresh.get(Shop, account.shop.id).business_timezone == name
        assert fresh.get(Shop, account.shop.id).country_code == country


def test_rejects_stale_confirmation_and_wrong_shop(client, db, account):
    payload = choice(account.shop)
    assert client.patch('/pwa/settings/commerce/timezone', json=payload).status_code == 200
    payload.update(business_timezone='Africa/Dakar', country_code='SN')
    assert client.patch('/pwa/settings/commerce/timezone', json=payload).status_code == 409
    payload.update(shop_id=9999)
    assert client.patch('/pwa/settings/commerce/timezone', json=payload).status_code == 409
    assert account.shop.business_timezone == 'Africa/Porto-Novo'


@pytest.mark.parametrize('role', ['STAFF', 'CASHIER'])
def test_unauthorized_confirmation_cannot_write(client, db, account, role):
    db.info['pwa_role'] = role
    assert client.patch('/pwa/settings/commerce/timezone', json=choice(account.shop)).status_code == 403
    assert account.shop.business_timezone is None


def test_cannot_write_or_read_another_merchants_timezone(client, db, account):
    merchant = Merchant(whatsapp_number='22997009902', shop_name='Other merchant')
    db.add(merchant); db.flush()
    other = Shop(merchant_id=merchant.id, name='Other', code='OTHER', business_timezone='Europe/Paris')
    db.add(other); db.commit()
    db.info['pwa_shop_id'] = other.id
    assert client.patch('/pwa/settings/commerce/timezone', json=choice(other)).status_code == 404
    with pytest.raises(HTTPException): zone(db, other.id)
    assert other.business_timezone == 'Europe/Paris'


@pytest.mark.parametrize('country,name', ZONES)
@pytest.mark.parametrize('day', [date(2026, 1, 1), date(2026, 3, 29), date(2026, 10, 25), date(2026, 12, 31)])
def test_local_day_bounds_and_half_open_midnight(country, name, day):
    tz = ZoneInfo(name)
    start, end = bounds(day, day, tz)
    assert start.astimezone(tz).date() == day
    assert start.astimezone(tz).hour == 0
    assert end.astimezone(tz).date() == day + timedelta(days=1)
    assert (end - timedelta(microseconds=1)).astimezone(tz).date() == day
    hours = 23 if name == 'Europe/Paris' and day == date(2026, 3, 29) else 25 if name == 'Europe/Paris' and day == date(2026, 10, 25) else 24
    assert (end-start).total_seconds() == hours*3600


@pytest.mark.parametrize('country,name', ZONES)
def test_relative_periods_use_shop_day_not_server_day(monkeypatch, country, name):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(pwa_finance, 'datetime', Clock)
    today = date(2026, 12, 31) if country == 'SN' else date(2027, 1, 1)
    tz = ZoneInfo(name)
    assert pwa_finance._period_dates('today', tz) == (today, today)
    assert pwa_finance._period_dates('yesterday', tz) == (today-timedelta(days=1),)*2
    assert pwa_finance._period_dates('month', tz) == (today.replace(day=1), today)
    assert pwa_finance._period_dates('week', tz) == (today-timedelta(days=today.weekday()), today)
    end = today.replace(day=1)-timedelta(days=1)
    assert pwa_finance._period_dates('previous_month', tz) == (end.replace(day=1), end)
    assert pwa_finance._period_dates('all', tz) == (None, None)


def test_manager_keeps_existing_configuration_permission(client, db, account):
    db.info['pwa_role'] = 'MANAGER'
    assert client.patch('/pwa/settings/commerce/timezone', json=choice(account.shop)).status_code == 200
    assert account.shop.business_timezone == 'Africa/Porto-Novo'


def test_activation_multishop_rollback_then_independent_confirmation(client, db, account):
    from app.models.user_shop_membership import UserShopMembership
    other = Shop(merchant_id=account.merchant.id, name='Second', code='SECOND')
    db.add(other); db.flush()
    db.add(UserShopMembership(shop_id=other.id, user_id=account.user.id, role='OWNER', is_active=False))
    db.commit()
    invite = invitation(db, account)
    choices = [choice(account.shop), choice(other, 'SN', 'Mars/Olympus')]
    payload = {'token':invite.token, 'password':'Synthetic-test-password!', 'shop_timezones':choices}
    assert client.post('/auth/activate', json=payload).status_code == 422
    db.expire_all()
    assert account.shop.business_timezone is None and other.business_timezone is None
    assert db.query(TransactionEvent).count() == 0
    assert invite.invitation.used_at is None
    choices[1]['business_timezone'] = 'Africa/Dakar'
    assert client.post('/auth/activate', json=payload).status_code == 200
    db.expire_all()
    assert (account.shop.country_code, account.shop.business_timezone) == ZONES[0]
    assert (other.country_code, other.business_timezone) == ZONES[1]
    assert db.query(TransactionEvent).count() == 2


def test_legacy_commerce_update_cannot_bypass_confirmation(client, db, account):
    payload = dict(shop_name='Timezone test',business_type='general_retail',country_code='BJ',
                   business_timezone='Africa/Porto-Novo',shop_id=account.shop.id,shop_country_code='BJ')
    assert client.patch('/pwa/settings/commerce',json=payload).status_code == 422
    assert account.shop.business_timezone is None


@pytest.mark.parametrize('name', ['localtime', 'posixrules', '/etc/localtime', 'Mars/Olympus'])
def test_settings_rejects_nonportable_or_invalid_timezone(client, db, account, name):
    assert client.patch('/pwa/settings/commerce/timezone',json=choice(account.shop,name=name)).status_code == 422
    assert account.shop.business_timezone is None
