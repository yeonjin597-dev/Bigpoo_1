"""
RQ7 로드뷰 짝 비교 (탐색적, 코딩 1) — python rq7_roadview.py
입력: sheets/1127_로드뷰_측정시트_v2_완료.xlsx (사람이 로드뷰를 직접 보고 기록, A/B 정답 비공개)
      out/1127_장수칸짝_정답표_코딩1만.xlsx (로드뷰 40쌍 시트)   ※ 둘 다 주소가 있어 깃허브에 올리지 않음
출력: out/1129_로드뷰_RQ7.xlsx (집계만, 주소 없음)
방법: 고위험 칸 vs 같은 250m 격자의 장수 칸(성향점수 짝). 예/아니오 항목 = McNemar 정확검정, 순서형 = Wilcoxon 부호순위.
      Q0이 '확인'이 아닌 칸이 있는 짝은 제외. 모든 칸이 같은 값인 항목(대중교통 보임)은 비교 불가로 표시.
"""
from pathlib import Path
import pandas as pd
from scipy import stats
from statsmodels.stats.contingency_tables import mcnemar

BASE = Path(__file__).resolve().parent
OUT = BASE / 'out'
BIN = {'예': 1, '아니오': 0, '경사': 1, '평지': 0}
ORD = {'Q2 접면 도로 차로 수': {'0(보행자전용·골목)': 0, 1: 1, 2: 2, '3 이상': 3, '1': 1, '2': 2},
       'Q5 입구 가시성': {'안 보임': 0, '일부 가림': 1, '잘 보임': 2},
       'Q7 양옆 빈 점포 수': {0: 0, 1: 1, 2: 2, 3: 3, 4: 4}}


def main():
    m = pd.read_excel(BASE / 'sheets' / '1127_로드뷰_측정시트_v2_완료.xlsx', sheet_name='측정')
    m = m[m['짝 번호'].notna()].assign(**{'짝 번호': lambda x: x['짝 번호'].astype(int), '층': lambda x: x['층'].astype(str)})
    key = pd.read_excel(OUT / '1127_장수칸짝_정답표_코딩1만.xlsx', sheet_name='로드뷰 40쌍')
    rows = [dict(짝=int(p['로드뷰 짝 번호']), role=r, 지번주소=s.split('|')[0], 층=s.split('|')[1])
            for _, p in key.iterrows() for r, s in [('고위험', p['고위험칸']), ('장수', p['장수칸'])]]
    m = m.merge(pd.DataFrame(rows), left_on=['짝 번호', '지번주소', '층'], right_on=['짝', '지번주소', '층'])
    ok = m[m['Q0 로드뷰 확인'] == '확인'].groupby('짝 번호')['role'].nunique()
    m = m[m['짝 번호'].isin(ok[ok == 2].index)]
    H, Lg = m[m.role == '고위험'].set_index('짝 번호').sort_index(), m[m.role == '장수'].set_index('짝 번호').sort_index()
    res = []
    for q in ['Q3 모퉁이 칸', 'Q4 보도 있음', 'Q8 대중교통 보임', 'Q9 경사']:
        h, l = H[q].map(BIN), Lg[q].map(BIN)
        if pd.concat([h, l]).nunique() < 2:
            res.append(dict(항목=q, 고위험='-', 장수='-', 검정='비교 불가 (모든 칸이 같은 값)', p=None, 짝=len(h))); continue
        tab = pd.crosstab(h, l).reindex(index=[0, 1], columns=[0, 1], fill_value=0).values
        res.append(dict(항목=q, 고위험=f'{h.mean():.0%}', 장수=f'{l.mean():.0%}', 검정='McNemar 정확검정', p=mcnemar(tab, exact=True).pvalue, 짝=len(h)))
    for q, mp in ORD.items():
        h, l = H[q].map(mp).astype(float), Lg[q].map(mp).astype(float)
        dlt = (h - l).dropna()
        p = stats.wilcoxon(dlt, zero_method='zsplit').pvalue if (dlt != 0).any() else 1.0
        res.append(dict(항목=q, 고위험=f'{h.mean():.2f}', 장수=f'{l.mean():.2f}', 검정='Wilcoxon 부호순위', p=p, 짝=len(dlt)))
    res = pd.DataFrame(res)
    note = pd.DataFrame({'항목': ['질문', '짝', '측정', '방법', '해석 주의'], '내용': [
        'RQ7: 이전 폐업이 많았던 칸(고위험)과 오래 버틴 칸(장수)이 눈에 보이는 입지 조건에서 다른가 (탐색적)',
        f'같은 250m 격자 안 성향점수 짝 중 무작위 40쌍(seed 42). 위치 확인 안 된 칸이 있는 짝 제외 → {len(H)}쌍',
        '사람이 카카오맵 로드뷰를 직접 보고 기록. 측정자에게 A/B 중 어느 쪽이 고위험인지 알리지 않음(블라인드). 항목 근거: Rundle et al. 2011, Kelly et al. 2013',
        '예/아니오 = McNemar 정확검정, 순서형 = Wilcoxon 부호순위 (짝 단위)',
        '로드뷰는 2025~2026년 사진이라 개업 당시 모습과 시점이 다름. 38쌍이라 검정력이 낮음. 검정 7개라 p < 0.05 하나는 우연일 수 있음.']})
    with pd.ExcelWriter(OUT / '1129_로드뷰_RQ7.xlsx') as w:
        note.to_excel(w, sheet_name='읽는 법', index=False)
        res.round(3).to_excel(w, sheet_name='짝 비교', index=False)
    print(res.round(3).to_string())


if __name__ == '__main__':
    main()
