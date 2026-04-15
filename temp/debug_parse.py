"""Debug script to check which CSV rows are skipped during parsing."""
import csv
import re
from datetime import time as time_type

def _cell_text(value):
    if value is None or str(value).strip() == '':
        return ''
    text = str(value).strip()
    return re.sub(r'^\*+\s*', '', text).strip()

def _parse_time_value(raw):
    text = _cell_text(raw).upper().replace(' ', '')
    if not text:
        raise ValueError('Empty time value')
    text = text.replace('NN', 'PM').replace('MN', 'AM')
    if text.endswith('AM') or text.endswith('PM'):
        suffix = text[-2:]
        core = text[:-2]
        hhmm = core.split(':')
        if len(hhmm) < 2:
            raise ValueError(f'Invalid time: {raw}')
        hour = int(hhmm[0])
        minute = int(hhmm[1])
        if suffix == 'AM':
            if hour == 12: hour = 0
        else:
            if hour != 12: hour += 12
        return time_type(hour, minute)
    m = re.fullmatch(r'(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?', text)
    if m:
        return time_type(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    return time_type.fromisoformat(text)

def _expand_day_value(raw):
    text = _cell_text(raw).upper().replace(' ', '')
    if not text: return []
    exact = {
        'MONDAY':['Monday'],'TUESDAY':['Tuesday'],'WEDNESDAY':['Wednesday'],
        'THURSDAY':['Thursday'],'FRIDAY':['Friday'],'SATURDAY':['Saturday'],
        'SUNDAY':['Sunday'],'MON':['Monday'],'TUE':['Tuesday'],'WED':['Wednesday'],
        'THU':['Thursday'],'FRI':['Friday'],'SAT':['Saturday'],'SUN':['Sunday'],
        'M':['Monday'],'T':['Tuesday'],'W':['Wednesday'],'TH':['Thursday'],
        'F':['Friday'],'S':['Saturday'],
        'MW':['Monday','Wednesday'],'TTH':['Tuesday','Thursday'],
        'FSA':['Friday','Saturday'],'MT':['Monday','Tuesday'],
    }
    if text in exact: return exact[text]
    tokens = []; i = 0
    while i < len(text):
        if text.startswith('TH', i): tokens.append('TH'); i += 2; continue
        ch = text[i]
        if ch in {'M','T','W','F','S'}: tokens.append(ch)
        i += 1
    tm = {'M':'Monday','T':'Tuesday','W':'Wednesday','TH':'Thursday','F':'Friday','S':'Saturday'}
    return list(dict.fromkeys([tm[t] for t in tokens if t in tm]))

def _to_num(v):
    try: return float(v)
    except: return 0.0

def _infer(lec, lab, st, et):
    l = _to_num(lec); b = _to_num(lab)
    if b > 0 and l <= 0: return 'lab'
    if l > 0 and b <= 0: return 'lecture'
    dur = (et.hour*60+et.minute) - (st.hour*60+st.minute)
    return 'lab' if dur >= 150 else 'lecture'

csv_path = r'Manual Checker Data\SP With Pseudo Manual Data - 22231s (2).csv'
with open(csv_path, encoding='utf-8-sig') as f:
    reader = csv.DictReader(f)
    skip_except = 0; skip_days = 0; total_entries = 0; total_rows = 0
    sat_entries = 0; night_1st2nd = 0
    skipped_rows = []
    for i, row in enumerate(reader, start=2):
        total_rows += 1
        try:
            days = _expand_day_value(row.get('DAY',''))
            st = _parse_time_value(row.get('TIMEFROM'))
            et = _parse_time_value(row.get('TIMETO'))
            mtype = _infer(row.get('LEC'), row.get('LAB'), st, et)
        except Exception as e:
            skip_except += 1
            skipped_rows.append((i, str(e), row.get('DAY',''), row.get('TIMEFROM',''), row.get('TIMETO','')))
            continue
        if not days: skip_days += 1; continue
        if mtype not in ('lecture','lab'): continue
        for d in days:
            total_entries += 1
            if d == 'Saturday':
                sat_entries += 1
            yr = row.get('YEAR_LEVEL','')
            try:
                yr_int = int(yr)
            except:
                yr_int = 99
            if yr_int <= 2 and st.hour >= 18:
                night_1st2nd += 1

    print(f'Total CSV rows: {total_rows}')
    print(f'Skipped by exception: {skip_except}')
    print(f'Skipped by empty days: {skip_days}')
    print(f'Total expanded entries: {total_entries}')
    print(f'Saturday entries: {sat_entries}')
    print(f'Night classes (yr 1-2, >=18:00): {night_1st2nd}')
    if skipped_rows:
        print('\nSkipped rows details:')
        for r in skipped_rows:
            print(f'  Row {r[0]}: {r[1]} | DAY={r[2]} FROM={r[3]} TO={r[4]}')
