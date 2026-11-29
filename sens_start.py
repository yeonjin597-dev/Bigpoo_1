"""
민감도: 계보 시작점 (D14, 코딩 3 질문 "왜 2010년?") — python sens_start.py → out/1129_민감도_계보시작점.xlsx
1) 근거 자료: 연도별 원자료 품질 — (가) 층까지 파싱되는 비율(= 칸에 배정 가능한 비율), (나) 하루에 200건 이상 몰린 '일괄 폐업일' 비중
2) 민감도: 계보 시작점을 2010(주분석) / 2005 / 2000 / 1990년으로 바꿔 make_kan_table을 다시 만들고 비교
   - 코호트(2013~2022 개업)·주표본(단일 점포 칸, 결측 없음)·통제변수(M2·M3)는 주분석 그대로
   - 비교: 첫 입점 비율, 이전 폐업 1회 이상 비율, M2 1회당 HR, 직전 가게 있는 가게만(M3 통제) 1회당 HR·범주 HR
   - 이전 폐업은 개업 직전 3년만 세므로(2013년 개업 → 2010년부터) 시작점을 앞당겨도 X 자체는 거의 그대로이고,
     바뀌는 것은 '첫 입점' 판정(칸내순번)이다.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from analysis_main import cox          # noqa: E402
from sens_short import main_sample     # noqa: E402
from kan_table import make_kan_table   # noqa: E402

OUT = BASE / 'out'
STARTS = ['2010-01-01', '2005-01-01', '2000-01-01', '1990-01-01']


def quality(raw):
    r = raw.copy()
    r['y'] = r['od'].dt.year
    q = r[(r['y'] >= 1990) & (r['y'] <= 2022)].groupby((r['y'] // 5) * 5).agg(
        개업=('od', 'size'), 층파싱_비율=('floor', lambda s: s.notna().mean()), 지번_비율=('jibun', lambda s: s.notna().mean()))
    q['칸 배정 가능 비율'] = r[(r['y'] >= 1990) & (r['y'] <= 2022)].assign(ok=lambda x: x['floor'].notna() & x['jibun'].notna()).groupby((r['y'] // 5) * 5)['ok'].mean()
    c = r[r['cd'].notna()].copy()
    per_day = c.groupby('cd').size()
    bulk_days = per_day[per_day >= 200].index
    c['bulk'] = c['cd'].isin(bulk_days)
    c['cy'] = c['cd'].dt.year
    b = c[(c['cy'] >= 1990) & (c['cy'] <= 2022)].groupby((c['cy'] // 5) * 5).agg(폐업=('cd', 'size'), 일괄폐업일_비중=('bulk', 'mean'))
    out = q.join(b, how='outer').rename_axis('5년 구간 시작')
    top = per_day.sort_values(ascending=False).head(10).rename('그날 폐업 건수').reset_index().rename(columns={'cd': '폐업일'})
    return out.reset_index(), top


def main():
    t, d, M2 = main_sample()
    M3 = M2 + ['other_floor_closures']
    raw = pd.read_pickle(OUT / 'raw_parsed.pkl')
    raw = raw[raw['지번주소'].fillna('').str.startswith('서울특별시') | raw['도로명주소'].fillna('').str.startswith('서울특별시')]
    qual, top = quality(raw)
    print(qual.round(3).to_string(), flush=True)
    rows = []
    for st in STARTS:
        k = make_kan_table(raw, start=st, already_standardized=True)
        kk = k[['관리번호', '이전폐업수', '칸내순번', '폐업여부', '생존기간']].rename(columns={'관리번호': 'license_id'})
        dd = d.drop(columns=['event_ours']).merge(kk, on='license_id', how='inner')
        dd = dd.assign(prior_closures=dd['이전폐업수'], event_ours=dd['폐업여부'], duration_days=dd['생존기간'])
        dd = dd[dd['duration_days'] > 0]
        o2, _, _ = cox(dd, ['prior_closures'], M2)
        sub = dd[dd['칸내순번'] > 1].copy()
        o3, _, _ = cox(sub, ['prior_closures'], M3)
        sub['pc1'] = (sub['prior_closures'] == 1).astype(float)
        sub['pc2'] = (sub['prior_closures'] >= 2).astype(float)
        oc, _, _ = cox(sub, ['pc1', 'pc2'], M3)
        rows.append({'계보 시작점': st[:4] + ('년 (주분석)' if st.startswith('2010') else '년'),
                     '주표본 가게 수': len(dd), '첫 입점 비율': (dd['칸내순번'] == 1).mean(),
                     '이전 폐업 1회 이상 비율': (dd['prior_closures'] >= 1).mean(),
                     'M2 1회당 HR': o2.iloc[0]['HR'], 'M2 CI': f"{o2.iloc[0]['CI_low']:.3f}–{o2.iloc[0]['CI_high']:.3f}",
                     '직전 가게 있는 가게 수': len(sub),
                     '직전 가게 있음: 1회당 HR (M3)': o3.iloc[0]['HR'], '직전 가게 있음: CI': f"{o3.iloc[0]['CI_low']:.3f}–{o3.iloc[0]['CI_high']:.3f}",
                     '직전 가게 있음: 1번 HR': oc.iloc[0]['HR'], '직전 가게 있음: 2번 이상 HR': oc.iloc[1]['HR'],
                     '2번 이상 CI': f"{oc.iloc[1]['CI_low']:.3f}–{oc.iloc[1]['CI_high']:.3f}"})
        print(rows[-1], flush=True)
    note = pd.DataFrame({'항목': ['질문', '근거 1 (칸 배정)', '근거 2 (폐업일)', '민감도', '읽는 법'], '내용': [
        '계보 시작점을 왜 2010년으로 했는가, 바꾸면 결과가 달라지는가 (코딩 3 질문, 결정 D14)',
        '칸 = 지번 + 층. 층까지 주소에 적힌 비율이 2010년 전 개업은 낮아 그 시기 가게 대부분을 칸에 배정할 수 없다 → 2010년 전 계보는 빈칸이 많다',
        '하루 200건 이상 폐업이 몰린 날(행정 일괄 정리로 추정)의 비중을 연도별로 비교',
        '시작점을 2010/2005/2000/1990년으로 바꿔 계보를 다시 만들고, 코호트·표본·통제는 그대로 둔 채 비교',
        'M2 HR은 개업 직전 3년만 보므로 거의 그대로여야 한다. 첫 입점 비율과 직전 가게 있는 가게 분석은 시작점에 따라 달라질 수 있다']})
    with pd.ExcelWriter(OUT / '1129_민감도_계보시작점.xlsx') as w:
        note.to_excel(w, sheet_name='읽는 법', index=False)
        pd.DataFrame(rows).round(4).to_excel(w, sheet_name='시작점별 결과', index=False)
        qual.round(4).to_excel(w, sheet_name='연도별 자료 품질', index=False)
        top.to_excel(w, sheet_name='폐업 몰린 날 상위 10', index=False)


if __name__ == '__main__':
    main()
