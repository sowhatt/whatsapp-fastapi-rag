"""Étapes base de la v71 (17/11) en UNE transaction : tout ou rien.

finance_acceptances, commercial_payments et payment_idempotence se bloquent
mutuellement (chacun n'autorise que ses propres manques). On les exécute dans
une seule transaction, chacun ne voyant que ses manques + ceux des étapes
suivantes, puis on exige un schéma v71 complet. En cas d'erreur : rollback,
la base n'est pas modifiée.
Usage : DATABASE_URL=postgresql+psycopg://... python -m deploy.v71_etapes --expected-database railway
"""
import argparse, json, os
from sqlalchemy import create_engine, text
from app.db import compatibility
import app.db.finance_acceptances as fa
import app.db.commercial_payments as cp
import app.db.payment_idempotence as pi

FA = {'missing table: public.sale_cancellations', 'missing table: public.customer_refunds',
      'missing table: public.refund_allocations', 'missing column: payments.effective_at',
      'missing column: shops.business_timezone'}
CP = {'missing table: public.supplier_payment_requests', 'missing column: supplier_payments.effective_at',
      'missing column: supplier_payments.effective_at_source', 'missing column: sales.currency_code',
      'missing column: purchases.currency_code', 'missing column: financial_entries.currency_code'}
PI = {'missing table: public.payment_requests'}
real = compatibility.inspect_compatibility


def hiding(ignored):
    return lambda c: [p for p in real(c) if p not in ignored]


def main():
    a = argparse.ArgumentParser(); a.add_argument('--expected-database', required=True); args = a.parse_args()
    engine = create_engine(os.environ['DATABASE_URL'])
    with engine.begin() as c:
        c.execute(text('SET LOCAL search_path TO public, pg_catalog'))
        before = real(c)
        unknown = sorted(set(before) - FA - CP - PI)
        if unknown:
            raise SystemExit('ARRÊT, rien modifié. Manques inattendus : ' + '; '.join(unknown))
        print('Manques v71 détectés :', len(before))
        fa.inspect_compatibility = hiding(CP)          # finance ignore déjà payment_requests
        print('finance_acceptances :', json.dumps(fa.migrate(c, args.expected_database)))
        cp.inspect_compatibility = hiding(PI)
        print('commercial_payments :', json.dumps(cp.migrate(c, args.expected_database)))
        print('payment_idempotence :', json.dumps(pi.migrate(c, args.expected_database)))
        after = real(c)
        if after:
            raise SystemExit('ARRÊT, annulé (rollback). Restent : ' + '; '.join(after))
        print('Schéma v71 complet.')
    engine.dispose()


if __name__ == '__main__':
    main()
