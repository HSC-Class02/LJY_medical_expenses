# 국민건강보험 의료비 통계

<<대시보드>> https://hsc-class02.github.io/LJY_medical_expenses/

[대시보드 HTML 다운로드](https://github.com/HSC-Class02/LJY_medical_expenses/raw/refs/heads/main/index.html) ·

[CSV 데이터](data/)

`index.html`을 내려받아 브라우저로 열면 전국 추이, 진료과목별, 지역별 탭을 이용할 수 있습니다. HTML에 데이터가 포함되어 있어 인터넷 연결 없이도 열립니다.

| 자료 | 집계 기준 | 원자료 |
| --- | --- | --- |
| 전국 의료비 | 건강보험환자 진료비 실태조사의 전국 추정액. 급여 공단부담금, 법정 본인부담금, 비급여 환자부담금 | [국민건강보험공단 2024년도 발표](https://www.nhis.or.kr/nhis/together/wbhaea01600m01.do?mode=view&articleNo=11008085) |
| 전국 급여 지급액 | 건강보험 급여 청구분의 공단 지급일 기준. 본인부담금은 진료비에서 급여비를 뺀 금액 | [국민건강보험공단 연도별 진료실적](https://www.nhis.or.kr/announce/wbhaec11406m01.do) |
| 진료과목별 급여 | 심평원 심사결정 기준. 병원급은 진료과목, 의원급은 의료기관 표시과목. 약국 제외, 선별급여 포함 | [심평원 의료기관종별 진료과목별 진료비](https://www.data.go.kr/data/15139382/fileData.do) |
| 지역별 급여 | 원자료와 지역 기준을 각 행의 비고에 표시. 공단 공개표는 건강보험 행만 집계. 심평원 자료는 의료기관 소재지 기준이며 약국 제외 | [심평원 시도별 의료기관종별 진료비](https://www.data.go.kr/data/15139381/fileData.do) |
| 지역별 급여(공단) | 시도별 진료실적에서 건강보험으로 표시된 행만 수록 | [공단 시도별 진료실적](https://www.data.go.kr/data/3034274/fileData.do) |
| 비급여 보고 | 조사 대상 월과 보고 대상 항목의 합계. 3월은 병·의원급, 9월은 병원급 기관 대상 | [국민건강보험공단 비급여 보고 자료실](https://www.nhis.or.kr/nbinfo/wbhfaa06200m39.do) |

전국 실태조사의 비급여는 치료 목적 진료를 기준으로 추정합니다. 2006–2013년 본인부담금과 총액은 공개 본인부담률로 계산한 값입니다. 금액은 CSV에서 원 단위로 표기하고, 원자료의 단위와 반올림 한계는 비고에 기록했습니다. 월별 비급여 보고액은 연간 급여 심사·지급액과 합산할 수 없습니다. 비어 있는 값은 해당 자료에서 확인하지 못한 금액입니다.

## 확인 가능한 집계 기간

전국 실태조사는 2006~2024년이며, 급여 지급실적은 1999~2025년 및 2026년 1~9월 누계입니다. 진료과와 지역은 각 탭의 자료 유형 및 기간 선택 목록에서 공개된 범위를 확인할 수 있습니다. 지역별 비급여 환자부담 총액은 확인한 공식 공개 자료에서 제공되지 않습니다.

## 자료 갱신

[Actions → Collect official medical expense data](https://github.com/HSC-Class02/LJY_medical_expenses/actions/workflows/collect.yml)에서 실행할 수 있습니다. 전국 보장률 추정액과 월별 비급여는 공단 발표 표에 맞춰 CSV를 갱신합니다. 공공데이터포털의 심평원 자료는 공공누리 제1유형이며, 자료명과 원본 링크는 각 행에 담았습니다.

```sh
python3 scripts/collect_payments.py
python3 scripts/collect_hira.py
python3 scripts/collect_nhis_regions.py --history
python3 scripts/build_dashboard.py
```

원본 파일을 직접 받은 경우 `python3 scripts/collect_hira.py --dataset 15139382 --file 원본.csv`처럼 불러올 수 있습니다. 지역 자료 번호는 `15139381` 또는 `15055561`입니다.
