// Project facts come from the SPI report, README, prototype_v2_report.md
// and the integrated rain + tide study. No numbers are invented here.

export type StatusTone = 'ok' | 'partial' | 'manual' | 'planned'

export const team = {
  title: 'Machine Learning Approaches for Urban Flood and Waterlogging Prediction in Mumbai',
  course: 'Third Year Diploma, Computer Engineering',
  college: 'M.H. Saboo Siddik Polytechnic, Mumbai',
  guide: 'Prof. Zaibunnisa Malik',
  members: [
    { name: 'Abbas Poonawala', roll: '240401' },
    { name: 'Ibrahim Nandarbarwala', roll: '240420' },
    { name: 'Shari Shaikh', roll: '240459' },
  ],
}

export const heroFacts = [
  {
    value: '14 m',
    label: 'Average elevation of Mumbai',
    detail: 'Most flood spots lie between 5 and 14 m above sea level (R14).',
  },
  {
    value: '150 yrs',
    label: 'Age of the storm-water drainage',
    detail: 'Waterlogging is linked to heavy concretization and an old drainage system (R14).',
  },
  {
    value: '59.66%',
    label: 'Built-up area in the Mithi catchment',
    detail: 'Rose from 1966 to 2009 (R12). The Poisar basin rose from 16.64% to 44.08% (R13).',
  },
  {
    value: '26 Jul 2005',
    label: 'Extreme rain met a high tide',
    detail: 'The extreme rainfall coincided with a high tide (R11, Navi Mumbai).',
  },
]

export const objectives = [
  'Compile Mumbai-only datasets for rainfall, terrain, tide, drainage and flood records.',
  'Build features from rainfall, terrain (HAND) and tide.',
  'Define waterlogging labels from Mumbai records.',
  'Develop detection and prediction models.',
  'Validate on independent Mumbai records against a rainfall-only baseline.',
]

export const stages = [
  {
    n: '01',
    name: 'Collect',
    text: 'Gather the Mumbai-only datasets listed in the data plan.',
    basis: 'Basis: R12, R13, R27, R30, R31',
  },
  {
    n: '02',
    name: 'Prepare',
    text: 'Clip to Mumbai, align data in time and space, and clean records.',
    basis: 'Basis: R31',
  },
  {
    n: '03',
    name: 'Engineer',
    text: 'Build features from rainfall, elevation or HAND, tide and land use.',
    basis: 'Basis: gap analysis',
  },
  {
    n: '04',
    name: 'Model',
    text: 'Train detection and prediction models. Chain the rainfall forecast to waterlogging.',
    basis: 'Basis: R1, R2, R27, R28',
  },
  {
    n: '05',
    name: 'Validate',
    text: 'Test on independent records and compare with a rainfall-only baseline.',
    basis: 'Basis: R2, R28, R31',
  },
]

export const results = [
  {
    value: '0.893',
    label: 'ROC-AUC on test years',
    detail: 'Logistic regression on daily rainfall, 2024–2025 test split. Was 0.768 before label cleaning.',
  },
  {
    value: '0.206',
    label: 'PR-AUC on test years',
    detail: 'Positives are rare (1.35%). This is 15.3× better than random, and 6× more learnable than before cleaning.',
  },
  {
    value: '27 mm',
    label: 'Simple 3-hour rainfall rule',
    detail: 'Test recall 0.360 with a false-alarm rate of 0.021. Precision 0.186.',
  },
  {
    value: 'No gain',
    label: 'Tide block added to rainfall model',
    detail: 'Test PR-AUC fell from 0.1481 to 0.1161. The tide features did not improve the rainfall-only baseline.',
  },
]

export const modelRows = [
  { model: 'Rule: 3-hour rain ≥ 27 mm', recall: '0.360', fa: '0.021', prec: '0.186', f1: '0.246', roc: '0.885', pr: '0.140', lift: '10.4×', best: false },
  { model: 'Logistic, daily rainfall', recall: '0.220', fa: '0.011', prec: '0.217', f1: '0.219', roc: '0.893', pr: '0.206', lift: '15.3×', best: true },
  { model: 'Logistic, compact (7 features)', recall: '0.339', fa: '0.019', prec: '0.194', f1: '0.247', roc: '0.871', pr: '0.133', lift: '9.9×', best: false },
  { model: 'Logistic, all features', recall: '0.131', fa: '0.008', prec: '0.186', f1: '0.154', roc: '0.878', pr: '0.106', lift: '7.9×', best: false },
  { model: 'HistGradientBoosting', recall: '0.263', fa: '0.025', prec: '0.127', f1: '0.171', roc: '0.881', pr: '0.166', lift: '12.4×', best: false },
  { model: 'RandomForest', recall: '0.237', fa: '0.030', prec: '0.098', f1: '0.138', roc: '0.880', pr: '0.150', lift: '11.2×', best: false },
  { model: 'XGBoost, all features', recall: '0.585', fa: '0.113', prec: '0.066', f1: '0.119', roc: '0.871', pr: '0.071', lift: '5.3×', best: false },
]

export const tideRows = [
  { metric: 'PR-AUC', rain: '0.1481', tide: '0.1161' },
  { metric: 'ROC-AUC', rain: '0.8911', tide: '0.8837' },
  { metric: 'Recall (FPR ≤ 15%)', rain: '0.7119', tide: '0.6398' },
  { metric: 'Precision', rain: '0.0921', tide: '0.0839' },
]

export const datasets: { source: string; role: string; coverage: string; status: string; tone: StatusTone }[] = [
  { source: 'Open-Meteo (ERA5-Land)', role: 'Daily and hourly rainfall', coverage: '2015 → present · 3 Mumbai points', status: 'Downloaded', tone: 'ok' },
  { source: 'IMD 0.25° gridded rainfall', role: 'Second rainfall source', coverage: '1901 → 2025 · 0.25° grid', status: 'Downloaded', tone: 'ok' },
  { source: 'NWIC daily rainfall (IMD)', role: 'Latest district rainfall', coverage: 'Rolling ~3-month window', status: 'Partial', tone: 'partial' },
  { source: 'OpenCity Mumbai monthly', role: 'Long monthly record', coverage: '1901–2021', status: 'Manual download', tone: 'manual' },
  { source: 'FES2014b tide model', role: 'Tide predictors', coverage: '2015–2026 · hourly · 4 wet cells', status: 'Validated (r = 0.9725)', tone: 'ok' },
  { source: 'INCOIS Mumbai gauge', role: 'Tide validation', coverage: 'Available samples only', status: 'Downloaded', tone: 'partial' },
  { source: 'SRTM 30 m DEM', role: 'Terrain elevation and slope', coverage: '~30 m · clipped to 24 wards', status: 'Downloaded', tone: 'ok' },
  { source: 'ESA WorldCover 2021', role: 'Land-cover fractions', coverage: '2021 · 10 m', status: 'Downloaded', tone: 'ok' },
  { source: 'OpenStreetMap', role: 'Drainage, land use, ward localities', coverage: '876 drains · 330 streams · 873 locality rows', status: 'Downloaded', tone: 'ok' },
  { source: 'Sentinel-1 / Sentinel-2', role: 'SAR and optical flood mapping', coverage: 'Scene-specific', status: 'Catalogue verified', tone: 'partial' },
  { source: 'Flood event polygons', role: 'Waterlogging labels and validation', coverage: '4,500 rows · 683 cleaned shapes · 24 wards', status: 'Needs ward-level records', tone: 'partial' },
  { source: 'GDELT', role: 'Event and news context', coverage: 'Audit columns only', status: 'Downloaded', tone: 'ok' },
]

export const hotspots = [
  { name: 'South Mumbai sample point', lat: 18.9585, lon: 72.8258 },
  { name: 'Hindmata / Parel sample point', lat: 19.0096, lon: 72.8422 },
  { name: 'Milan Subway vicinity sample point', lat: 19.1032, lon: 72.8401 },
  { name: 'Andheri East sample point', lat: 19.1197, lon: 72.8695 },
  { name: 'Kurla sample point', lat: 19.0726, lon: 72.8845 },
  { name: 'Sion sample point', lat: 19.0435, lon: 72.8619 },
]

export const dailySample = {
  labels: ['01', '03', '05', '07', '09', '11', '13', '15', '17', '19', '21', '23'],
  data: [4, 9, 18, 12, 31, 54, 23, 76, 42, 28, 91, 35],
}

export const monthlySample = {
  labels: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
  data: [1, 1, 2, 8, 42, 510, 820, 590, 310, 85, 18, 4],
}

export const eventSample = {
  labels: ['26 Jul 2005', 'Jul 2006', 'Jul 2019', 'Jul 2022', 'Jul 2024', 'Jul 2025'],
  data: [94, 61, 86, 67, 42, 58],
}
