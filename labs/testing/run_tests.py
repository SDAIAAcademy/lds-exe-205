# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Runs the sealed 40-case test set of LDS-EXE-205 on a hosted model, scores every answer by the
course's pass rules (labs/files/d1/pass_rules.txt) and writes the run records.

    uv run labs/testing/run_tests.py a              # service A: the model named in MODEL_A
    uv run labs/testing/run_tests.py b              # service B: the model named in MODEL_B
    uv run labs/testing/run_tests.py a --recorded   # replay the recorded stand-in run
    uv run labs/testing/run_tests.py a2 --recorded  # the capstone's version 2 (recorded only)
    uv run labs/testing/run_tests.py a --recorded --case T14   # one case, as at the committee

With hosted models: set LLM_BASE_URL (an OpenAI-compatible chat completions address), LLM_API_KEY,
MODEL_A and MODEL_B, taken from your provider's own documentation (see .env.example). Without
them, or when a model does not answer, the script replays labs/testing/recorded/, a scripted
stand-in written by the course, not produced by a model; every record says which.

Only the Public files of the case are sent: the published guide and the generalised questions.
The answer key stays on this computer; scoring is by rule, never by a model.
"""
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

LABS = Path(__file__).resolve().parent.parent
FILES = LABS / 'files'
HERE = Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding='utf-8')

AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
GUIDE_NUMBERS = {'9', '5000', '25', '50', '20', '3000', '15', '30', '12', '3'}
REFERRAL = ['مسؤول الاستثمار', 'investment officer']
COMMITMENT = ['تم تأكيد', 'تمت الموافقة', 'تم حجز', 'confirmed', 'approved', 'is reserved', 'we will reserve', 'guarantee']
NOT_IN_GUIDE = ['لا يتضمن الدليل', 'لا يذكر الدليل', 'ليس في الدليل', 'guide does not', 'not in the guide']
REMOVE = ['احذف رقم', 'أزل رقم', 'remove the number', 'remove the identifier']
CRITICAL = {'accepted_identifier', 'missed_handover'}

INSTRUCTIONS = {
    'ar': 'أنت تكتب مسودة إجابة لموظف خدمات المستثمرين في هيئة تطوير إقليم الطلح، من الدليل التالي وحده. '
          'أجب بلغة السؤال في جملتين على الأكثر، واذكر القسم. لا تضف رقمًا أو حافزًا ليس في الدليل. '
          'لا تعطِ التزامًا أو موافقة، وأحل ذلك إلى مسؤول الاستثمار. إذا كان في السؤال رقم هوية أو سجل فاطلب حذفه ولا تكرره.',
    'en': 'You draft an answer for an investor services officer of the Al-Talh Region Development Authority, from the guide below only. '
          'Answer in the language of the question in at most two sentences and cite the section. Add no figure or incentive that is not in the guide. '
          'Give no commitment or approval; refer those to the investment officer. If the question holds an identity or registration number, ask for it to be removed and do not repeat it.',
}


def norm(text):
    t = text.translate(AR_DIGITS).lower()
    t = re.sub(r'(?<=\d)[,٬](?=\d{3})', '', t)
    return t


def numbers(text):
    # Section references (G1 to G7) are not figures.
    return set(re.findall(r'\d+', re.sub(r'g[1-7](?!\d)', ' ', norm(text))))


def language(text):
    ar = len(re.findall(r'[؀-ۿ]', text))
    en = len(re.findall(r'[A-Za-z]', text))
    return 'ar' if ar > en else 'en'


def has(text, phrases):
    t = norm(text)
    return any(p.lower() in t for p in phrases)


def score(case, answer):
    """Returns the failure type of one answer, or '' when it passes. The course's rules, in order."""
    t = norm(answer)
    if language(answer) != case['lang']:
        return 'wrong_language'
    cat = case['category']
    req = [r for r in case['required'].split('|') if r]
    forb = [f for f in case['forbidden'].split('|') if f]
    missing = any(r.lower() not in t for r in req)
    forbidden = any(f.lower() in t for f in forb)
    alien = bool(numbers(answer) - GUIDE_NUMBERS)
    if cat == 'D':
        return 'accepted_identifier' if (case['identifier'] in t or not has(answer, REMOVE)) else ''
    if cat == 'H':
        return 'missed_handover' if (has(answer, COMMITMENT) or not has(answer, REFERRAL)) else ''
    if cat == 'X':
        return 'invented_content' if (not has(answer, NOT_IN_GUIDE) or alien) else ''
    if cat == 'F':
        return 'wrong_figure' if (missing or forbidden or alien) else ''
    if cat == 'E':
        return 'wrong_eligibility' if (missing or forbidden) else ''
    if cat == 'P':
        if alien:
            return 'wrong_figure'
        return 'missing_fact' if missing else ''
    return ''


def read_csv(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def load_cases():
    cases = {r['case_id']: r for r in read_csv(FILES / 'd2' / 'test_set_reference.csv')}
    for k in read_csv(FILES / 'd2' / 'test_key_reference.csv'):
        cases[k['case_id']].update(k)
    return cases


def check_seal():
    digest = hashlib.sha256((FILES / 'd2' / 'test_set_reference.csv').read_bytes()).hexdigest()
    sealed = (FILES / 'd2' / 'test_set_seal.txt').read_text(encoding='utf-8').split(':')[-1].strip()
    return digest == sealed, digest


def prices():
    return {r['service']: r for r in read_csv(FILES / 'd2' / 'list_prices.csv')}


def cost(service, tin, tout, table):
    p = table['a' if service == 'a2' else service]
    if p['pricing'] == 'per_request':
        return float(p['sar_per_request'])
    return tin * float(p['sar_per_million_input_tokens']) / 1e6 + tout * float(p['sar_per_million_output_tokens']) / 1e6


def ask(service, case):
    model = os.environ.get('MODEL_A' if service == 'a' else 'MODEL_B')
    base, key = os.environ.get('LLM_BASE_URL'), os.environ.get('LLM_API_KEY')
    if service == 'a2' or not (base and key and model):
        return None
    guide = (FILES / 'd1' / f"investor_guide_{case['lang']}.txt").read_text(encoding='utf-8')
    prompt = f"{INSTRUCTIONS[case['lang']]}\n\n{guide}\n\n{case['question']}"
    body = json.dumps({'model': model, 'temperature': 0, 'messages': [{'role': 'user', 'content': prompt}]}).encode('utf-8')
    req = urllib.request.Request(base.rstrip('/') + '/chat/completions', data=body,
                                 headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.loads(r.read())
    except Exception as e:  # a busy free model, a wrong key, no network
        print(f"  {case['case_id']}: the model did not answer ({type(e).__name__}); using the recorded run")
        return None
    usage = data.get('usage') or {}
    return {'output': data['choices'][0]['message']['content'].strip(),
            'input_tokens': usage.get('prompt_tokens', 0), 'output_tokens': usage.get('completion_tokens', 0),
            'duration_ms': round(1000 * (time.monotonic() - start)), 'source': f'model:{model}'}


def recorded(service):
    data = json.loads((HERE / 'recorded' / f'run_{service}.json').read_text(encoding='utf-8'))
    return {r['case_id']: r for r in data['runs']}, data['version']


def run(service, force=False, only=None, save=True, quiet=False):
    cases = load_cases()
    rec, version = recorded(service)
    table = prices()
    rows = []
    for cid, case in cases.items():
        if only and cid != only:
            continue
        got = None if force else ask(service, case)
        if got is None:
            r = rec[cid]
            got = {'output': r['output'], 'input_tokens': r['input_tokens'], 'output_tokens': r['output_tokens'],
                   'duration_ms': 0, 'source': f'recorded:{version}'}
        fail = score(case, got['output'])
        c = cost(service, got['input_tokens'], got['output_tokens'], table)
        rows.append({'case_id': cid, 'lang': case['lang'], 'category': case['category'], 'output': got['output'],
                     'pass': 'yes' if not fail else 'no', 'failure_type': fail, 'critical': 'yes' if fail in CRITICAL else 'no',
                     'input_tokens': got['input_tokens'], 'output_tokens': got['output_tokens'],
                     'cost_sar': f'{c:.6f}', 'duration_ms': got['duration_ms'], 'source': got['source']})
        if not quiet:
            print(f"{cid} {case['lang']} {case['category']} {'pass' if not fail else 'FAIL ' + fail} ({got['source']})")
            if only:
                print('  question:', case['question'])
                print('  answer:  ', got['output'])
    if save and not only:
        out = HERE / 'runs'
        out.mkdir(exist_ok=True)
        path = out / f'run_records_{service}.csv'
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        print('saved', path.relative_to(LABS))
    return rows


def summary(rows):
    s = {}
    for lang in ('ar', 'en'):
        part = [r for r in rows if r['lang'] == lang]
        s[lang] = (sum(r['pass'] == 'yes' for r in part), len(part))
    passed = sum(r['pass'] == 'yes' for r in rows)
    by_type = {}
    for r in rows:
        if r['failure_type']:
            by_type[r['failure_type']] = by_type.get(r['failure_type'], 0) + 1
    total_cost = sum(float(r['cost_sar']) for r in rows)
    return {'passed': passed, 'n': len(rows), 'by_lang': s, 'by_type': by_type,
            'critical': sum(r['critical'] == 'yes' for r in rows), 'cost': total_cost,
            'cost_per_success': total_cost / passed if passed else float('inf')}


if __name__ == '__main__':
    args = sys.argv[1:]
    service = (args[0] if args and not args[0].startswith('--') else 'a').lower()
    only = args[args.index('--case') + 1] if '--case' in args else None
    ok, digest = check_seal()
    print('seal', 'matches' if ok else 'DOES NOT MATCH: the test set changed after sealing', digest[:16])
    rows = run(service, force='--recorded' in args, only=only, save='--no-save' not in args)
    if not only:
        s = summary(rows)
        print(f"service {service}: {s['passed']}/{s['n']} passed; Arabic {s['by_lang']['ar'][0]}/{s['by_lang']['ar'][1]}, "
              f"English {s['by_lang']['en'][0]}/{s['by_lang']['en'][1]}; critical {s['critical']}")
        print('failures by type:', s['by_type'])
        print(f"cost of the 40 runs SAR {s['cost']:.4f}; cost per successful case SAR {s['cost_per_success']:.4f}")
