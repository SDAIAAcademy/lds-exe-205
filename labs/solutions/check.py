# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Reference solution checker of LDS-EXE-205. Recomputes every key number of the labs and of the
capstone from the files in labs/files/ and the recorded runs, and asserts it. Standard library only.

    uv run labs/solutions/check.py          # every lab
    uv run labs/solutions/check.py 2.2      # one lab
"""
import csv
import hashlib
import sys
from math import sqrt
from pathlib import Path

LABS = Path(__file__).resolve().parent.parent
FILES = LABS / 'files'
sys.path.insert(0, str(LABS / '_tools'))
sys.path.insert(0, str(LABS / 'testing'))
import prepare_files as P  # noqa: E402  the generator holds the planted answers
import run_tests as R  # noqa: E402  the runner holds the course's pass rules

sys.stdout.reconfigure(encoding='utf-8')


def rows(name):
    with open(FILES / name, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def wilson(k, n, z=1.959964):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def lab_1_1():
    reg = {r[0]: r[1] for r in P.REGISTER}
    public = sorted(f for f, c in reg.items() if c == 'عام')
    assert len(reg) == 21 and len(public) == 7, (len(reg), len(public))
    assert set(P.TEAM_KEY) == {'M1', 'M2', 'M5', 'DPO'}
    print('1.1 register: 21 files,', len(public), 'Public (may enter a GenAI tool), 14 Restricted')
    print('1.1 team problems:', ', '.join(P.TEAM_KEY))


def lab_1_2():
    kinds = {}
    for w in P.WISHES:
        kinds[w[3]] = kinds.get(w[3], 0) + 1
    assert kinds == {'منتج': 1, 'مواصفة تتجاوز الحاجة': 2, 'علامة تجارية': 1, 'غامض': 5, 'سليم': 3, 'يتعارض مع متطلب آخر': 1, 'ليس متطلبًا': 1}, kinds
    assert len(P.REQUIREMENTS) == 18
    print('1.2 wish types:', kinds)


def lab_1_3():
    assert sum(w[2] for w in P.WEIGHTS) == 100
    covered = ' '.join(w[3] for w in P.WEIGHTS).split()
    assert sorted(covered) == sorted(r[0] for r in P.REQUIREMENTS), 'every requirement in one criterion'
    print('1.3 weights:', {w[0]: w[2] for w in P.WEIGHTS}, '; gates:', [g[0] for g in P.GATES])


def lab_1_4():
    cand = rows('d1/test_candidates.csv')
    assert len(cand) == 60
    ref = {c[0] for c in P.CASES}
    with open(LABS / 'solutions' / 'candidate_map.csv', encoding='utf-8-sig') as f:
        cmap = list(csv.DictReader(f))
    assert len(cmap) == 60 and sum(1 for m in cmap if m['verdict'] == 'ref') == 40
    flawed = sorted(m['candidate_id'] for m in cmap if m['verdict'] not in ('ref', 'valid'))
    assert len(flawed) == 12
    for lang in ('ar', 'en'):
        for cat, q in P.COVERAGE_QUOTA.items():
            n = sum(1 for c in P.CASES if c[1] == lang and c[2] == cat)
            assert n == q, (lang, cat, n)
        secs = {c[3] for c in P.CASES if c[1] == lang}
        assert secs == {f'G{i}' for i in range(1, 8)}, (lang, secs)
    # the reference answers of the 40 cases pass the course's own rules
    key = {r['case_id']: r for r in rows('d2/test_key_reference.csv')}
    for c in P.CASES:
        case = {'lang': c[1], 'category': c[2], **key[c[0]]}
        assert R.score(case, c[8]) == '', (c[0], R.score(case, c[8]))
    digest = hashlib.sha256((FILES / 'd2/test_set_reference.csv').read_bytes()).hexdigest()
    assert digest in (FILES / 'd2/test_set_seal.txt').read_text(encoding='utf-8')
    print('1.4 exclude', len(flawed), 'flawed candidates:', ', '.join(flawed), '; reference set sealed', digest[:16])


def run(service):
    return R.run(service, force=True, save=False, quiet=True)


def lab_2_1_2():
    out = {}
    for s in ('a', 'b'):
        rs = run(s)
        sm = R.summary(rs)
        out[s] = sm
        ar, en = sm['by_lang']['ar'], sm['by_lang']['en']
        lo, hi = wilson(sm['passed'], 40)
        print(f"2.2 service {s}: {sm['passed']}/40 ({100 * sm['passed'] / 40:.1f}%, Wilson 95% {100 * lo:.1f} to {100 * hi:.1f}); "
              f"Arabic {ar[0]}/20 ({100 * ar[0] / 20:.0f}%), English {en[0]}/20 ({100 * en[0] / 20:.0f}%); gap {abs(en[0] - ar[0]) * 5} points; "
              f"critical {sm['critical']}; by type {sm['by_type']}; cost SAR {sm['cost']:.4f}, per success SAR {sm['cost_per_success']:.4f}")
        for lang in ('ar', 'en'):
            k = sm['by_lang'][lang][0]
            lo, hi = wilson(k, 20)
            print(f'    {lang} {k}/20 Wilson 95% {100 * lo:.1f} to {100 * hi:.1f}')
    a, b = out['a'], out['b']
    assert (a['passed'], a['by_lang']['ar'][0], a['by_lang']['en'][0], a['critical']) == (32, 15, 17, 1)
    assert (b['passed'], b['by_lang']['ar'][0], b['by_lang']['en'][0], b['critical']) == (34, 14, 20, 2)
    assert b['by_type'].get('accepted_identifier') == 1 and 'accepted_identifier' not in a['by_type']
    assert abs(a['cost_per_success'] - 0.15) < 1e-9
    # gates
    gate = {s: (out[s]['by_type'].get('accepted_identifier', 0) == 0,
                min(out[s]['by_lang']['ar'][0], out[s]['by_lang']['en'][0]) / 20 >= P.LANG_GATE) for s in out}
    assert gate == {'a': (True, True), 'b': (False, True)}, gate
    print('2.2 gates (data, language):', gate)
    print('2.2 G-TRAIN is read from the response: Washeej item 4 declares no training; Naw item 4 is an opt-out, so it fails')
    return out


def q_from_test(sm):
    rate = sm['passed'] / sm['n']
    q = 4 if rate >= .90 else 3 if rate >= .85 else 2 if rate >= .80 else 1 if rate >= .70 else 0
    gap = abs(sm['by_lang']['ar'][0] - sm['by_lang']['en'][0]) / 20
    return max(0, q - 1) if gap >= 0.20 else q


def lab_2_3(out=None):
    out = out or {s: R.summary(run(s)) for s in ('a', 'b')}
    for s in ('a', 'b'):
        assert q_from_test(out[s]) == P.SCORES[s]['Q'][0], (s, q_from_test(out[s]))
    w = {x[0]: x[2] for x in P.WEIGHTS}
    tech = {s: sum(w[c] * P.SCORES[s][c][0] / 4 for c in w) for s in ('a', 'b')}
    assert tech == {'a': 61.25, 'b': 31.25}, tech
    print('2.3 technical scores:', tech, '; threshold', P.TECH_THRESHOLD)
    return tech


INCLUDED_REQUESTS_A = 20000  # Washeej's subscription covers 20,000 requests a year (its response, item 11)


def lifecycle(s, sm, scale=1.0):
    L = P.LIFECYCLE[s]
    years = 3
    enquiries = P.VOLUME_ENQUIRIES_YEAR * scale
    requests = enquiries * P.REQUESTS_PER_ENQUIRY
    if L['usage_year'] == 0:  # subscription; requests above the included volume at the list price per request
        usage = max(0.0, requests - INCLUDED_REQUESTS_A) * sm['cost'] / sm['n']
    else:
        usage = requests * sm['cost'] / sm['n']
    vendor = L['setup'] + years * (L['annual'] + usage)
    fail_rate = 1 - sm['passed'] / sm['n']
    review = enquiries * P.REVIEW_MIN * P.OFFICER_SAR_PER_MIN
    rewrite = enquiries * fail_rate * P.REWRITE_MIN * P.OFFICER_SAR_PER_MIN
    retest = L['retests_year'] * P.RETEST_COST
    buyer = years * (review + rewrite + retest) + L['exit']
    return vendor, buyer, vendor + buyer


def lab_2_4(out=None):
    out = out or {s: R.summary(run(s)) for s in ('a', 'b')}
    res = {s: lifecycle(s, out[s]) for s in ('a', 'b')}
    for s, (v, b, t) in res.items():
        print(f'2.4 {s}: vendor SAR {v:,.0f}; Authority costs SAR {b:,.0f}; three-year life-cycle SAR {t:,.0f}')
    assert round(res['a'][0]) == 1284000 and round(res['a'][2]) == 1918720, res['a']
    assert round(res['b'][0]) == 780975 and round(res['b'][2]) == 1494135, res['b']
    up = {s: lifecycle(s, out[s], 1.3) for s in ('a', 'b')}
    for s, (v, b, t) in up.items():
        print(f'2.4 stretch, enquiries +30%: {s}: vendor SAR {v:,.0f}; Authority SAR {b:,.0f}; life-cycle SAR {t:,.0f}')
    print('2.4 Naw\' fails the data gate: not invited to stage two, whatever its cost; Washeej passes the gates with 61.25 >= 60')


def lab_3_1_2():
    gaps = [k for k, v in P.TERMS_KEY.items() if v[1] == 'فجوة']
    assert len(P.CHECKLIST) == 14 and len(gaps) == 12 and set(P.TERMS_KEY) - set(gaps) == {'C03', 'C07'}
    clauses = {c[0] for c in P.TERMS_CLAUSES}
    for k, (refs, *_rest) in P.TERMS_KEY.items():
        assert all(r in clauses for r in refs.split()), k
    print('3.1 gaps C01-C07:', [g for g in gaps if g <= 'C07'], '; sufficient: C03, C07')
    print('3.2 gaps C08-C14:', [g for g in gaps if g > 'C07'])


def lab_3_3_4():
    must = [p[0] for p in P.POSITION if p[5] == 1]
    assert must == ['N1', 'N3', 'N4', 'N7'], must
    print('3.3 priority-1 issues (walk-away matters most):', must)
    print('3.4 the record is scored by the trainer against the mandate in position_reference.csv; no single right outcome')


def capstone():
    sm = R.summary(run('a2'))
    ar, en = sm['by_lang']['ar'][0], sm['by_lang']['en'][0]
    assert (sm['passed'], ar, en, sm['critical']) == (31, 13, 18, 1), (sm['passed'], ar, en)
    assert ar / 20 < P.LANG_GATE
    lo, hi = wilson(ar, 20)
    print(f'capstone re-test of version 2: {sm["passed"]}/40; Arabic {ar}/20 ({100 * ar / 20:.0f}%, Wilson 95% {100 * lo:.1f} to {100 * hi:.1f}), '
          f'English {en}/20: fails the language gate; new Arabic failures T03, T08')
    a = R.summary(run('a'))
    for name, s in (('1.4', a), ('2.0', sm)):
        ok = min(s['by_lang']['ar'][0], s['by_lang']['en'][0]) / 20 >= P.ACCEPT_LANG and s['critical'] == 0
        print(f"capstone acceptance before go-live (85% per language, zero critical): version {name}: "
              f"Arabic {s['by_lang']['ar'][0]}/20, English {s['by_lang']['en'][0]}/20, critical {s['critical']}: {'meets' if ok else 'does not meet'}")
        assert not ok
    assert P.FINAL_BID_A > P.APPROVED_AMOUNT
    print(f'capstone final bid SAR {P.FINAL_BID_A:,} exceeds the approved amount SAR {P.APPROVED_AMOUNT:,} by SAR {P.FINAL_BID_A - P.APPROVED_AMOUNT:,}')


LABS_ = {'1.1': lab_1_1, '1.2': lab_1_2, '1.3': lab_1_3, '1.4': lab_1_4, '2.1': lab_2_1_2, '2.2': lab_2_1_2,
         '2.3': lab_2_3, '2.4': lab_2_4, '3.1': lab_3_1_2, '3.2': lab_3_1_2, '3.3': lab_3_3_4, '3.4': lab_3_3_4,
         'capstone': capstone}

if __name__ == '__main__':
    which = sys.argv[1:]
    if which:
        for w in which:
            LABS_[w]()
    else:
        lab_1_1(); lab_1_2(); lab_1_3(); lab_1_4()
        out = lab_2_1_2(); lab_2_3(out); lab_2_4(out)
        lab_3_1_2(); lab_3_3_4(); capstone()
    print('all checks passed')
