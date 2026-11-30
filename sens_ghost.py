"""
민감도: 영업상태명 · '유령 인허가' 점검 (D16, 코딩 3 지적) — python sens_ghost.py → out/1130_민감도_영업상태_유령인허가.xlsx

코딩 3 지적
  (1) 폐업 여부를 폐업일자만으로 판단하고 영업상태명(영업/폐업/휴업/취소·말소)을 쓰지 않는다.
  (2) D13 이후 '폐업일자 없음 = 영업 중' 가게를 연도 제한 없이 계보에 넣었다. 실제로는 문을 닫았는데 신고가 안 된
      오래된 인허가(유령 인허가)가 '동시 영업 이웃'으로 잡히면 단일 점포 칸 판정이 틀어질 수 있다.
점검
  1) 영업상태명 × 폐업일자 유무 교차표 (서울, 원본 그대로)
  2) 유령 인허가 추정: 인허가상 영업 중인 가게가 상가정보(2026-09) 음식점과 같은 지번에 있는지, 개업 시기별 비교.
     최근 개업(실제 영업 가능성 높음)의 매칭률을 기준으로, 오래된 가게의 매칭률이 얼마나 낮은지 본다.
  3) 민감도 (주분석 코호트·통제 그대로, 계보와 단일 점포 칸 판정을 다시 계산)
     G1: 2010년 전 개업·영업 중·상가정보 같은 지번에 음식점 없음 → 계보에서 제외
     G2: 2010년 전 개업·영업 중 전부 → 계보에서 제외 (상한, D13 전 방식과 같음)
     G3: 주분석 + 코호트 중 영업 중인데 상가정보 같은 지번에 음식점 없는 가게를 표본에서 제외 (결과 변수 오분류 점검)
"""
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import lineage as L                     # noqa: E402
from analysis_main import cox           # noqa: E402
from cox_models import prepare          # noqa: E402
from kan_table import make_kan_table    # noqa: E402
from merge_external import max_concurrent  # noqa: E402

OUT = BASE / 'out'


def load():
    raw = pd.read_pickle(OUT / 'raw_parsed.pkl')
    raw = raw[raw['지번주소'].fillna('').str.startswith('서울특별시') | raw['도로명주소'].fillna('').str.startswith('서울특별시')]
    s = pd.read_csv(L.SBIZ_IN, dtype=str, usecols=['상권업종대분류명', '지번주소'])
    food_jibun = set(s.loc[s['상권업종대분류명'] == '음식', '지번주소'].str.strip())
    raw = raw.copy()
    raw['sbiz_food_same_jibun'] = raw['jibun'].isin(food_jibun)
    return raw


def status_table(raw):
    t = pd.crosstab(raw['영업상태명'].fillna('없음'), raw['cd'].isna().map({True: '폐업일자 없음', False: '폐업일자 있음'}),
                    margins=True, margins_name='합계')
    return t.reset_index()


def ghost_table(raw):
    op = raw[raw['cd'].isna() & raw['jibun'].notna()].copy()
    y = op['od'].dt.year
    op['개업 시기'] = pd.cut(y, [0, 1989, 1999, 2004, 2009, 2014, 2019, 2100],
                          labels=['~1989', '1990~99', '2000~04', '2005~09', '2010~14', '2015~19', '2020~'])
    g = op.groupby('개업 시기', observed=True).agg(영업중_가게=('관리번호', 'size'),
                                              상가정보_같은지번_음식점_있음=('sbiz_food_same_jibun', 'mean'))
    base = op.loc[y >= 2020, 'sbiz_food_same_jibun'].mean()
    g['유령 추정 비율(기준 대비 부족분)'] = (1 - g['상가정보_같은지번_음식점_있음'] / base).clip(lower=0)
    g['유령 추정 건수'] = (g['영업중_가게'] * g['유령 추정 비율(기준 대비 부족분)']).round()
    return g.reset_index(), base


def main_universe():
    t = pd.read_parquet(OUT / 'analysis_table_v2.parquet')
    full, cat_cols, yr_cols, _ = prepare(t)
    M1 = cat_cols + yr_cols + ['log_area', 'site_age_y']
    M2 = M1 + ['hex_closure_rate_3y', 'hex_density_100', 'hex_density_100_sq']
    M3 = M2 + ['other_floor_closures']
    return full, M2, M3


def rebuilt_sample(raw_f, full, M3):
    """계보·이전 폐업·결과·단일 점포 칸을 raw_f로 다시 만들고, 통제변수는 주분석 값을 쓴다."""
    k = make_kan_table(raw_f, already_standardized=True)
    kk = k[['관리번호', '이전폐업수', '폐업여부', '생존기간', '칸ID']].rename(columns={'관리번호': 'license_id'})
    lin = L.build_lineage(raw_f)
    mc = max_concurrent(lin, 30, 'mc30_new').rename_axis('칸ID').reset_index()
    kk = kk.merge(mc, on='칸ID', how='left')
    dd = full.drop(columns=['event_ours']).merge(kk, on='license_id', how='inner')
    dd = dd[dd['mc30_new'] <= 1]
    dd = dd.assign(prior_closures=dd['이전폐업수'], event_ours=dd['폐업여부'], duration_days=dd['생존기간'])
    dd = dd.dropna(subset=M3 + ['prior_closures', 'duration_days'])
    return dd[dd['duration_days'] > 0]


def main():
    t0 = time.time()
    raw = load()
    st = status_table(raw)
    gh, base = ghost_table(raw)
    print(st.to_string(), '\n', gh.round(3).to_string(), '\n기준(2020~ 개업) 매칭률', round(base, 4), flush=True)

    full, M2, M3 = main_universe()
    d0 = full[full['single_unit_site']].dropna(subset=M3 + ['prior_closures', 'duration_days'])
    d0 = d0[d0['duration_days'] > 0]
    old_open = raw['cd'].isna() & (raw['od'] < L.LINEAGE_START)
    rows = []

    def add(label, dd, note):
        o, _, _ = cox(dd, ['prior_closures'], M2)
        r = o.iloc[0]
        rows.append({'분석': label, '주표본 가게 수': len(dd), '폐업': int(dd['event_ours'].sum()),
                     'M2 1회당 HR': r['HR'], 'CI': f"{r['CI_low']:.3f}–{r['CI_high']:.3f}", 'p': r['p'], '비고': note})
        print(rows[-1], f'{time.time() - t0:.0f}s', flush=True)

    add('주분석', d0, 'D13 계보 (2010년 이후 영업 중 전부)')
    g1 = old_open & ~raw['sbiz_food_same_jibun']
    add('G1 유령 추정 제외', rebuilt_sample(raw[~g1], full, M3),
        f'2010년 전 개업·영업 중·상가정보 같은 지번 음식점 없음 {int(g1.sum()):,}건을 계보에서 제외')
    add('G2 오래된 영업 중 전부 제외 (상한)', rebuilt_sample(raw[~old_open], full, M3),
        f'2010년 전 개업·영업 중 {int(old_open.sum()):,}건을 계보에서 제외')
    lid_noshop = set(raw.loc[raw['cd'].isna() & ~raw['sbiz_food_same_jibun'], '관리번호'])
    d3 = d0[~d0['license_id'].isin(lid_noshop)]
    add('G3 결과 오분류 점검', d3,
        f'코호트 중 영업 중인데 상가정보 같은 지번 음식점 없는 {len(d0) - len(d3):,}곳을 표본에서 제외')

    note = pd.DataFrame({'항목': ['질문', '확인 1', '확인 2', '민감도', '한계'], '내용': [
        '영업상태명을 안 쓰는 문제, 폐업일자 없는 오래된 인허가(유령)가 단일 점포 칸 판정을 틀어지게 하는가 (코딩 3, D16)',
        '원본의 영업상태명은 영업/정상과 폐업 두 값뿐이고, 폐업일자 유무와 거의 완전히 일치한다 (교차표 시트)',
        '상가정보(2026-09) 같은 지번 음식점 존재 여부로 유령 인허가를 추정. 2020년 이후 개업 가게의 매칭률을 기준으로 본다',
        'G1·G2는 계보와 단일 점포 칸을 다시 계산, G3는 결과 변수 오분류 가능 가게를 뺀다. 통제변수는 주분석 값',
        '상가정보는 2026년 한 시점이라 과거 시점의 영업 여부는 알 수 없다. 지번 단위 매칭이라 층·상호는 보지 않는다']})
    with pd.ExcelWriter(OUT / '1130_민감도_영업상태_유령인허가.xlsx') as w:
        note.to_excel(w, sheet_name='읽는 법', index=False)
        st.to_excel(w, sheet_name='영업상태×폐업일자', index=False)
        gh.round(4).to_excel(w, sheet_name='유령 인허가 추정', index=False)
        pd.DataFrame(rows).round(4).to_excel(w, sheet_name='민감도 결과', index=False)
    print('done', f'{time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
